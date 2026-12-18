"""Laboratory Authentication, Token Management, and Dual-State Gatekeeper Service.

Enforces:
- Password authentication using Argon2id with anti-timing attack dummy verification.
- Refresh token generation, SHA-256 storage, and single-use rotation with reuse detection.
- Audience isolation: JWT tokens issued strictly with aud="imperium:lab".
- Tenant-scoped context binding: tenant identity derived exclusively from the authenticated user.
- Dual-State Gatekeeper: checks Laboratory status and Subscription status on operational requests.
- Redis caching with immediate invalidation on suspension, renewal, or expiry.
- Password reset via 6-digit OTP sent to registered email with 15-minute TTL.
"""

import asyncio
import hashlib
import json
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.audit import record_audit_log
from app.common.email import normalize_email
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    BadRequestError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)
from app.core.security.jwt import AUDIENCE_LAB, JwtService, get_jwt_service
from app.core.security.password import PasswordService, validate_password_strength
from app.core.security.totp import TotpHelper
from app.infrastructure.db.rls import reset_super_admin_context, set_super_admin_context
from app.infrastructure.redis.client import get_redis_client
from app.infrastructure.redis.rate_limiter import RateLimitResult, SlidingWindowRateLimiter
from app.modules.common.enums import (
    ActorType,
    EmailLogStatus,
    LaboratoryStatus,
    OtpPurpose,
    SubscriptionStatus,
    UserType,
)
from app.modules.laboratories.auth_schemas import (
    LabForgotPasswordRequest,
    LabForgotPasswordResponse,
    LabLoginRequest,
    LabLoginResponse,
    LabLogoutResponse,
    LabRefreshTokenResponse,
    LabResetPasswordRequest,
    LabResetPasswordResponse,
    LabUserSummary,
)
from app.modules.laboratories.models import Laboratory, LabUser
from app.modules.licenses.models import EmailLog, OtpChallenge, RefreshSession
from app.modules.licenses.otp_service import OtpService
from app.modules.notifications.email_service import EmailService
from app.modules.notifications.tasks import send_email_task
from app.modules.platform.models import PlatformAdmin
from app.modules.subscriptions.models import Subscription

logger = logging.getLogger("app.lab.auth")

GATEKEEPER_CACHE_TTL_SECONDS = 60

# Rate limiter instance for auth endpoints (Redis DB 3)
_auth_rate_limiter = SlidingWindowRateLimiter(db=3)


class LabAuthService:
    """Service handling laboratory login, token rotation, password resets, and gatekeeping."""

    def __init__(
        self,
        settings: Settings | None = None,
        jwt_service: JwtService | None = None,
        hasher: PasswordService | None = None,
        otp_service: OtpService | None = None,
        email_service: EmailService | None = None,
        totp_helper: TotpHelper | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.jwt_service = jwt_service or get_jwt_service(self.settings)
        self.hasher = hasher or PasswordService(settings=self.settings)
        self.otp_service = otp_service or OtpService(settings=self.settings)
        self.email_service = email_service or EmailService(settings=self.settings)
        self.totp_helper = totp_helper or TotpHelper(self.settings)

    def _check_rate_limit(self, key: str, limit: int, window_seconds: int) -> RateLimitResult:
        """Check rate limit for a given key. Raises UnauthorizedError if limit exceeded."""
        # This is a synchronous wrapper that will be called from async methods
        # We need to use asyncio.create_task or run in executor, but for simplicity
        # we'll add the actual async calls in the methods themselves
        pass

    # --------------------------------------------------------------------------
    # 1. Laboratory Login
    # --------------------------------------------------------------------------
    async def login(
        self,
        db: AsyncSession,
        payload: LabLoginRequest,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> LabLoginResponse:
        """Authenticates laboratory credentials and returns tokens and active status."""
        canonical_email = normalize_email(payload.email)

        # Rate limit: 5 requests per minute per IP
        if client_ip:
            rate_result = await _auth_rate_limiter.check(
                key=f"lab:login:ip:{client_ip}",
                limit=5,
                window_seconds=60,
            )
            if not rate_result.allowed:
                raise UnauthorizedError(
                    message="Too many login attempts. Please try again later.",
                    code="RATE_LIMIT_EXCEEDED",
                    details={"retry_after_seconds": rate_result.retry_after},
                )

        # Allow querying across tenants for credential verification
        await set_super_admin_context(db, True)

        try:
            query = (
                select(LabUser)
                .options(
                    selectinload(LabUser.laboratory),
                    selectinload(LabUser.tenant),
                )
                .where(LabUser.normalized_email == canonical_email)
            )
            user = (await db.execute(query)).scalar_one_or_none()

            if not user:
                # Dummy verification to equalize response timing
                PasswordService.dummy_verify()
                raise UnauthorizedError("Invalid email or password.")

            # Verify password hash
            is_valid_pw = PasswordService.verify_password(payload.password, user.password_hash)
            if not is_valid_pw:
                raise UnauthorizedError("Invalid email or password.")

            if not user.is_active:
                raise UnauthorizedError(
                    "Account is inactive or disabled. Please contact administrator."
                )

            # Optional MFA check
            if user.is_mfa_enabled and user.mfa_secret:
                challenge_token = secrets.token_urlsafe(32)
                redis_mfa = get_redis_client(db=4)
                await redis_mfa.set(
                    f"lab:mfa:challenge:{challenge_token}",
                    json.dumps({"user_id": str(user.id), "tenant_id": str(user.tenant_id)}),
                    ex=300,
                )
                user_summary = LabUserSummary.model_validate(user)
                return LabLoginResponse(
                    access_token=None,
                    refresh_token=None,
                    token_type="Bearer",  # noqa: S106
                    expires_in=0,
                    user=user_summary,
                    laboratory_status=user.laboratory.status,
                    subscription_status="UNKNOWN",
                    is_active=False,
                    mfa_required=True,
                    mfa_challenge_token=challenge_token,
                )

            # Query latest subscription record
            sub_query = (
                select(Subscription)
                .where(Subscription.laboratory_id == user.laboratory_id)
                .order_by(Subscription.created_at.desc())
            )
            subscription = (await db.execute(sub_query)).scalars().first()

            # Evaluate dual-state gatekeeper status
            now = datetime.now(UTC)
            lab_active = user.laboratory.status == LaboratoryStatus.ACTIVE.value
            sub_active = (
                subscription is not None
                and subscription.status == SubscriptionStatus.ACTIVE.value
                and (subscription.end_date is None or subscription.end_date >= now)
            )
            is_active = lab_active and sub_active

            # Create refresh session in database
            raw_refresh = secrets.token_hex(64)
            token_hash = hashlib.sha256(raw_refresh.encode("utf-8")).hexdigest()
            session_id = uuid.uuid4()
            refresh_expires_at = now + timedelta(days=self.settings.refresh_token_expire_days)

            session_record = RefreshSession(
                id=session_id,
                user_type=UserType.LAB_USER.value,
                user_id=user.id,
                tenant_id=user.tenant_id,
                token_hash=token_hash,
                expires_at=refresh_expires_at,
                is_revoked=False,
                ip_address=client_ip,
                user_agent=user_agent,
            )
            db.add(session_record)

            # Update last login timestamp
            user.last_login_at = now

            # Issue JWT access token strictly bound to AUDIENCE_LAB
            access_token = self.jwt_service.create_access_token(
                subject=str(user.id),
                audience=AUDIENCE_LAB,
                session_id=str(session_id),
                role=user.role,
                user_type=UserType.LAB_USER.value,
                tenant_id=str(user.tenant_id),
            )

            # Record login audit log
            await record_audit_log(
                session=db,
                actor_type=ActorType.LAB_USER,
                actor_id=user.id,
                action="LAB_USER_LOGIN",
                entity_type="LabUser",
                entity_id=str(user.id),
                tenant_id=user.tenant_id,
                laboratory_id=user.laboratory_id,
                ip_address=client_ip,
                user_agent=user_agent,
                details={
                    "email": user.email,
                    "is_active": is_active,
                    "lab_status": user.laboratory.status,
                    "sub_status": subscription.status if subscription else None,
                },
            )

            await db.commit()

            # Seed Redis gatekeeper cache
            await self.cache_tenant_gatekeeper_state(
                tenant_id=user.tenant_id,
                lab_status=user.laboratory.status,
                sub_status=subscription.status if subscription else "NO_SUBSCRIPTION",
                is_active=is_active,
                end_date=subscription.end_date.isoformat()
                if subscription and subscription.end_date
                else None,
            )

            user_summary = LabUserSummary.model_validate(user)
            return LabLoginResponse(
                access_token=access_token,
                refresh_token=raw_refresh,
                token_type="Bearer",  # noqa: S106
                expires_in=self.settings.access_token_expire_minutes * 60,
                user=user_summary,
                laboratory_status=user.laboratory.status,
                subscription_status=subscription.status if subscription else "NO_SUBSCRIPTION",
                is_active=is_active,
                mfa_required=False,
                mfa_challenge_token=None,
            )
        finally:
            await reset_super_admin_context(db)

    # --------------------------------------------------------------------------
    # 2. Refresh Token Rotation
    # --------------------------------------------------------------------------
    async def refresh_tokens(
        self,
        db: AsyncSession,
        refresh_token: str,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> LabRefreshTokenResponse:
        """Rotates refresh token and generates fresh access token."""
        token_hash = hashlib.sha256(refresh_token.encode("utf-8")).hexdigest()

        query = select(RefreshSession).where(
            RefreshSession.token_hash == token_hash,
            RefreshSession.user_type == UserType.LAB_USER.value,
        )
        session_record = (await db.execute(query)).scalar_one_or_none()

        if not session_record:
            # Support rotating sessions issued via UnifiedAuthService (UserSession)
            from app.modules.users.auth_service import UnifiedAuthService as MultiTenantAuthService

            multi_auth = MultiTenantAuthService(
                settings=self.settings, jwt_service=self.jwt_service
            )
            user_tokens = await multi_auth.refresh_access_token(
                db=db,
                refresh_token=refresh_token,
                client_ip=client_ip,
                user_agent=user_agent,
            )
            return LabRefreshTokenResponse(
                access_token=user_tokens.access_token,
                refresh_token=user_tokens.refresh_token,
                token_type=user_tokens.token_type,
                expires_in=user_tokens.expires_in,
            )

        if session_record.is_revoked:
            # Token reuse detected! Invalidate all sessions for this user
            await db.execute(
                update(RefreshSession)
                .where(RefreshSession.user_id == session_record.user_id)
                .values(is_revoked=True)
            )
            await db.commit()
            logger.warning(
                "Refresh token reuse detected for lab user %s. Revoked all sessions.",
                session_record.user_id,
            )
            raise UnauthorizedError(
                "Revoked refresh token presented. All active sessions have been terminated."
            )

        now = datetime.now(UTC)
        if session_record.expires_at < now:
            session_record.is_revoked = True
            await db.commit()
            raise UnauthorizedError("Refresh token has expired. Please log in again.")

        # Single-use rotation: Revoke current session
        session_record.is_revoked = True

        # Fetch associated user
        await set_super_admin_context(db, True)
        try:
            user = await db.get(LabUser, session_record.user_id)
            if not user or not user.is_active:
                raise UnauthorizedError("User account is inactive or disabled.")

            # Create new session
            new_raw_refresh = secrets.token_hex(64)
            new_hash = hashlib.sha256(new_raw_refresh.encode("utf-8")).hexdigest()
            new_session_id = uuid.uuid4()
            new_expires = now + timedelta(days=self.settings.refresh_token_expire_days)

            new_session = RefreshSession(
                id=new_session_id,
                user_type=UserType.LAB_USER.value,
                user_id=user.id,
                tenant_id=user.tenant_id,
                token_hash=new_hash,
                expires_at=new_expires,
                is_revoked=False,
                ip_address=client_ip,
                user_agent=user_agent,
            )
            db.add(new_session)

            # Issue new JWT
            new_access_token = self.jwt_service.create_access_token(
                subject=str(user.id),
                audience=AUDIENCE_LAB,
                session_id=str(new_session_id),
                role=user.role,
                user_type=UserType.LAB_USER.value,
                tenant_id=str(user.tenant_id),
            )

            await db.commit()

            return LabRefreshTokenResponse(
                access_token=new_access_token,
                refresh_token=new_raw_refresh,
                token_type="Bearer",  # noqa: S106
                expires_in=self.settings.access_token_expire_minutes * 60,
            )
        finally:
            await reset_super_admin_context(db)

    # --------------------------------------------------------------------------
    # 3. Logout
    # --------------------------------------------------------------------------
    async def logout(
        self,
        db: AsyncSession,
        refresh_token: str | None = None,
        session_id: uuid.UUID | None = None,
    ) -> LabLogoutResponse:
        """Revokes active refresh session (supporting both LabUser and UserSession records)."""
        from app.core.security.jwt import JwtService
        from app.modules.users.models import UserSession

        await set_super_admin_context(db, True)
        try:
            if refresh_token:
                token_hash = JwtService.hash_refresh_token(refresh_token)
                await db.execute(
                    update(RefreshSession)
                    .where(RefreshSession.token_hash == token_hash)
                    .values(is_revoked=True)
                )
                await db.execute(
                    update(UserSession)
                    .where(UserSession.refresh_token_hash == token_hash)
                    .values(is_active=False)
                )
                await db.commit()
            elif session_id:
                await db.execute(
                    update(RefreshSession)
                    .where(RefreshSession.id == session_id)
                    .values(is_revoked=True)
                )
                await db.execute(
                    update(UserSession).where(UserSession.id == session_id).values(is_active=False)
                )
                await db.commit()
        finally:
            await reset_super_admin_context(db)

        return LabLogoutResponse(message="Successfully logged out.")

    # --------------------------------------------------------------------------
    # 4. Forgot Password Flow (OTP Generation)
    # --------------------------------------------------------------------------
    async def forgot_password(
        self,
        db: AsyncSession,
        payload: LabForgotPasswordRequest,
        client_ip: str,
        user_agent: str | None = None,
    ) -> LabForgotPasswordResponse:
        """Issues an OTP verification code to the registered email without enumeration."""
        canonical_email = normalize_email(payload.email)

        # Rate limit: 3 requests per hour per email
        rate_result = await _auth_rate_limiter.check(
            key=f"lab:forgot_password:email:{canonical_email}",
            limit=3,
            window_seconds=3600,
        )
        if not rate_result.allowed:
            raise UnauthorizedError(
                message="Too many password reset requests. Please try again later.",
                code="RATE_LIMIT_EXCEEDED",
                details={"retry_after_seconds": rate_result.retry_after},
            )

        await set_super_admin_context(db, True)
        try:
            # Check LabUser and PlatformAdmin directories
            query_lab = select(LabUser).where(
                LabUser.normalized_email == canonical_email,
                LabUser.is_active.is_(True),
            )
            lab_user = (await db.execute(query_lab)).scalar_one_or_none()

            query_admin = select(PlatformAdmin).where(
                PlatformAdmin.email == canonical_email,
                PlatformAdmin.is_active.is_(True),
            )
            admin_user = (await db.execute(query_admin)).scalar_one_or_none()

            target_id = lab_user.id if lab_user else (admin_user.id if admin_user else None)

            if target_id:
                # Create OTP challenge with 15-minute TTL
                raw_code, challenge = await self.otp_service.create_otp_challenge(
                    session=db,
                    email=canonical_email,
                    purpose=OtpPurpose.PASSWORD_RESET,
                    ip_address=client_ip,
                    reference_id=target_id,
                    user_agent=user_agent,
                    ttl_minutes=15,
                    max_attempts=3,
                )

                # Render transactional password reset email
                subject, html_body, text_body = self.email_service.render_password_reset_email(
                    recipient_email=canonical_email,
                    otp_code=raw_code,
                    valid_minutes=15,
                )

                # Create audit log in email_logs
                email_log = EmailLog(
                    id=uuid.uuid4(),
                    laboratory_id=lab_user.laboratory_id if lab_user else None,
                    tenant_id=lab_user.tenant_id if lab_user else None,
                    recipient_email=canonical_email,
                    template_name="PASSWORD_RESET",
                    subject=subject,
                    status=EmailLogStatus.QUEUED.value,
                    retry_count=0,
                )
                db.add(email_log)
                await db.commit()

                # Dispatch background delivery worker with test SMTP settings if available
                send_email_task.delay(
                    email_log_id_str=str(email_log.id),
                    recipient_email=canonical_email,
                    subject=subject,
                    html_content=html_body,
                    text_content=text_body,
                    smtp_host=self.settings.smtp_host,
                    smtp_port=self.settings.smtp_port,
                    smtp_user=self.settings.smtp_user,
                    smtp_password=self.settings.smtp_password.get_secret_value()
                    if self.settings.smtp_password
                    else "",
                    smtp_use_tls=self.settings.smtp_use_tls,
                    smtp_use_ssl=self.settings.smtp_use_ssl,
                    smtp_from_email=self.settings.smtp_from_email,
                    smtp_from_name=self.settings.smtp_from_name,
                )

            # Generic response returned for all inputs
            return LabForgotPasswordResponse(
                message="If the email is registered, password reset instructions have been sent."
            )
        finally:
            await reset_super_admin_context(db)

    # --------------------------------------------------------------------------
    # 5. Reset Password Flow (OTP Verification & Password Update)
    # --------------------------------------------------------------------------
    async def reset_password(
        self,
        db: AsyncSession,
        payload: LabResetPasswordRequest,
        client_ip: str,
        user_agent: str | None = None,
    ) -> LabResetPasswordResponse:
        """Verifies OTP and resets user password, terminating all prior sessions."""
        # 1. Enforce password complexity policy
        val_res = validate_password_strength(payload.new_password)
        if not val_res.is_valid:
            raise BadRequestError(
                f"Password does not meet security criteria: {'; '.join(val_res.errors)}"
            )

        canonical_email = normalize_email(payload.email)

        # Rate limit: 5 requests per hour per email
        rate_result = await _auth_rate_limiter.check(
            key=f"lab:reset_password:email:{canonical_email}",
            limit=5,
            window_seconds=3600,
        )
        if not rate_result.allowed:
            raise UnauthorizedError(
                message="Too many password reset attempts. Please try again later.",
                code="RATE_LIMIT_EXCEEDED",
                details={"retry_after_seconds": rate_result.retry_after},
            )

        await set_super_admin_context(db, True)
        try:
            # 2. Locate active OTP challenge
            now = datetime.now(UTC)
            challenge_query = (
                select(OtpChallenge)
                .where(
                    OtpChallenge.email == canonical_email,
                    OtpChallenge.purpose == OtpPurpose.PASSWORD_RESET.value,
                    OtpChallenge.consumed_at.is_(None),
                    OtpChallenge.expires_at >= now,
                )
                .order_by(OtpChallenge.created_at.desc())
            )
            challenge = (await db.execute(challenge_query)).scalars().first()

            if not challenge:
                raise BadRequestError("Invalid or expired verification code.")

            # 3. Verify OTP code
            is_valid, err_msg = await self.otp_service.verify_otp_challenge(
                session=db,
                challenge_id=challenge.id,
                submitted_code=payload.otp_code,
            )
            if not is_valid:
                await db.commit()
                raise BadRequestError(err_msg or "Invalid verification code.")

            # 4. Find user(s) and update password hash
            user_query = select(LabUser).where(LabUser.normalized_email == canonical_email)
            lab_user = (await db.execute(user_query)).scalar_one_or_none()

            admin_query = select(PlatformAdmin).where(PlatformAdmin.email == canonical_email)
            admin_user = (await db.execute(admin_query)).scalar_one_or_none()

            if (not lab_user or not lab_user.is_active) and (
                not admin_user or not admin_user.is_active
            ):
                raise BadRequestError("Unable to reset password for this account.")

            new_password_hash = self.hasher.hash(payload.new_password)

            if lab_user and lab_user.is_active:
                lab_user.password_hash = new_password_hash
                # Revoke active sessions for lab user
                await db.execute(
                    update(RefreshSession)
                    .where(
                        RefreshSession.user_id == lab_user.id,
                        RefreshSession.is_revoked.is_(False),
                    )
                    .values(is_revoked=True)
                )

                await record_audit_log(
                    session=db,
                    actor_type=ActorType.LAB_USER,
                    actor_id=lab_user.id,
                    action="LAB_USER_PASSWORD_RESET",
                    entity_type="LabUser",
                    entity_id=str(lab_user.id),
                    tenant_id=lab_user.tenant_id,
                    laboratory_id=lab_user.laboratory_id,
                    ip_address=client_ip,
                    user_agent=user_agent,
                    details={"email": lab_user.email, "outcome": "SUCCESS"},
                )

            if admin_user and admin_user.is_active:
                admin_user.password_hash = new_password_hash
                await record_audit_log(
                    session=db,
                    actor_type=ActorType.PLATFORM_ADMIN,
                    actor_id=admin_user.id,
                    action="PLATFORM_ADMIN_PASSWORD_RESET",
                    entity_type="PlatformAdmin",
                    entity_id=str(admin_user.id),
                    ip_address=client_ip,
                    user_agent=user_agent,
                    details={"email": admin_user.email, "outcome": "SUCCESS"},
                )

            await db.commit()

            return LabResetPasswordResponse(
                message="Password reset successfully. You may now log in with your new password."
            )
        finally:
            await reset_super_admin_context(db)

    # --------------------------------------------------------------------------
    # 6. Dual-State Gatekeeper Evaluation & Cache Helpers
    # --------------------------------------------------------------------------
    async def cache_tenant_gatekeeper_state(
        self,
        tenant_id: uuid.UUID | str,
        lab_status: str,
        sub_status: str,
        is_active: bool,
        end_date: str | None = None,
    ) -> None:
        """Stores tenant gatekeeper state in Redis cache with short TTL."""
        try:
            redis_client = get_redis_client(db=0)
            cache_key = f"tenant:state:{str(tenant_id)}"
            payload = {
                "laboratory_status": lab_status,
                "subscription_status": sub_status,
                "is_active": is_active,
                "end_date": end_date,
            }
            await redis_client.set(
                cache_key,
                json.dumps(payload),
                ex=GATEKEEPER_CACHE_TTL_SECONDS,
            )
        except Exception as exc:
            logger.warning("Failed writing to tenant gatekeeper cache for %s: %s", tenant_id, exc)

    async def invalidate_tenant_gatekeeper_cache(self, tenant_id: uuid.UUID | str) -> None:
        """Evicts tenant gatekeeper cache upon suspension, reactivation, renewal, or expiry."""
        try:
            redis_client = get_redis_client(db=0)
            cache_key = f"tenant:state:{str(tenant_id)}"
            await redis_client.delete(cache_key)
            logger.info("Evicted gatekeeper cache for tenant: %s", tenant_id)
        except Exception as exc:
            logger.warning("Failed evicting gatekeeper cache for %s: %s", tenant_id, exc)

    async def evaluate_tenant_gatekeeper(
        self,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        laboratory_id: uuid.UUID,
    ) -> dict[str, Any]:
        """Evaluates whether the tenant satisfies dual-state active requirements.

        Returns status dictionary or raises HTTP 403 Forbidden with structured code.
        Implements cache stampede protection using Redis distributed lock.
        """
        cache_key = f"tenant:state:{str(tenant_id)}"
        lock_key = f"tenant:state:lock:{str(tenant_id)}"
        redis_client = get_redis_client(db=0)

        # 1. Try Redis cache first
        try:
            cached_raw = await redis_client.get(cache_key)
            if cached_raw:
                state = json.loads(cached_raw)
                if not state.get("is_active"):
                    self._assert_state_or_raise(state)
                return state
        except Exception as exc:
            logger.debug("Redis gatekeeper lookup bypassed: %s", exc)

        # 2. Cache miss - acquire distributed lock to prevent stampede
        lock_acquired = False
        try:
            # Try to acquire lock with 5 second TTL (enough for DB query + cache seed)
            lock_acquired = await redis_client.set(lock_key, "1", nx=True, ex=5)

            if not lock_acquired:
                # Another request is populating cache - wait briefly and retry cache read
                await asyncio.sleep(0.05)  # 50ms
                cached_raw = await redis_client.get(cache_key)
                if cached_raw:
                    state = json.loads(cached_raw)
                    if not state.get("is_active"):
                        self._assert_state_or_raise(state)
                    return state
                # If still no cache, proceed to DB evaluation (fallback)

            # 3. Database evaluation (only one request reaches here due to lock)
            await set_super_admin_context(db, True)
            try:
                lab = await db.get(Laboratory, laboratory_id)
                if not lab:
                    raise NotFoundError("Associated laboratory not found.")

                sub_query = (
                    select(Subscription)
                    .where(Subscription.laboratory_id == laboratory_id)
                    .order_by(Subscription.created_at.desc())
                )
                sub = (await db.execute(sub_query)).scalars().first()

                now = datetime.now(UTC)
                lab_active = lab.status == LaboratoryStatus.ACTIVE.value
                sub_active = (
                    sub is not None
                    and sub.status == SubscriptionStatus.ACTIVE.value
                    and (sub.end_date is None or sub.end_date >= now)
                )
                is_active = lab_active and sub_active

                state = {
                    "laboratory_status": lab.status,
                    "subscription_status": sub.status if sub else "NO_SUBSCRIPTION",
                    "is_active": is_active,
                    "end_date": sub.end_date.isoformat() if sub and sub.end_date else None,
                }

                # Seed cache
                await self.cache_tenant_gatekeeper_state(
                    tenant_id=tenant_id,
                    lab_status=state["laboratory_status"],
                    sub_status=state["subscription_status"],
                    is_active=is_active,
                    end_date=state["end_date"],
                )

                if not is_active:
                    self._assert_state_or_raise(state)

                return state
            finally:
                await reset_super_admin_context(db)
        finally:
            # Release lock if we acquired it
            if lock_acquired:
                try:
                    await redis_client.delete(lock_key)
                except Exception as exc:
                    logger.debug("Failed to release gatekeeper lock for %s: %s", tenant_id, exc)

    def _assert_state_or_raise(self, state: dict[str, Any]) -> None:
        """Raises specific HTTP 403 structured errors when tenant access is blocked."""
        lab_status = state.get("laboratory_status")
        if lab_status == LaboratoryStatus.SUSPENDED.value:
            raise ForbiddenError(
                message="Laboratory access is currently suspended. Please contact platform support.",
                code="LAB_SUSPENDED",
                details={"laboratory_status": lab_status},
            )

        if lab_status != LaboratoryStatus.ACTIVE.value:
            raise ForbiddenError(
                message=f"Laboratory is not active (current status: {lab_status}).",
                code="LAB_INACTIVE",
                details={"laboratory_status": lab_status},
            )

        sub_status = state.get("subscription_status")
        end_date = state.get("end_date")
        raise ForbiddenError(
            message="Laboratory subscription has expired. Please renew your subscription.",
            code="SUBSCRIPTION_EXPIRED",
            details={"subscription_status": sub_status, "end_date": end_date},
        )


_default_lab_auth_service: LabAuthService | None = None


def get_lab_auth_service(request: Request | None = None) -> LabAuthService:
    """Returns LabAuthService instance scoped to the app instance or default singleton.

    Uses the app's state settings when called within a FastAPI request, and falls back
    to a default instance when called from service/background layers without a request.
    """
    global _default_lab_auth_service
    if request is not None:
        if not hasattr(request.app.state, "lab_auth_service"):
            request.app.state.lab_auth_service = LabAuthService(settings=request.app.state.settings)
        return request.app.state.lab_auth_service
    if _default_lab_auth_service is None:
        _default_lab_auth_service = LabAuthService()
    return _default_lab_auth_service
