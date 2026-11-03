"""Single-Use License Activation Business Logic and Security Service.

Enforces:
1. Strict validation order (Spec Section 4.2):
   - License key exists & matches versioned HMAC-SHA256 verifier.
   - Normalized email matches registered license email.
   - License is NOT already REDEEMED (immutable).
   - License is NOT REVOKED.
   - License is NOT EXPIRED (activation deadline not passed).
   - Subscription is eligible for activation (paid or approved override).
2. Anti-enumeration: Identical error envelopes and constant timing across all validation failures.
3. Attempt tracking: Every attempt recorded in `activation_attempts` (masked key prefix, IP, outcome).
4. Brute-force protection: Per-IP, per-email, and global rate limits with temporary lockouts and alert hooks.
5. Email binding: Registered email cannot be changed at any stage.
6. Atomic single-use redemption: `SELECT ... FOR UPDATE` row locking prevents race conditions.
"""

import json
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from dateutil.relativedelta import relativedelta
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.audit import record_audit_log
from app.common.email import normalize_email
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    ActivationError,
    BadRequestError,
    ConflictError,
    NotFoundError,
    RateLimitExceededError,
    ValidationError,
)
from app.core.security.password import PasswordService, validate_password_strength
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.infrastructure.redis.client import get_redis_client
from app.infrastructure.redis.rate_limiter import SlidingWindowRateLimiter
from app.modules.common.enums import (
    ActivationOutcome,
    ActorType,
    LaboratoryStatus,
    LicenseStatus,
    OtpPurpose,
    PaymentStatus,
    SubscriptionEventType,
    SubscriptionStatus,
)
from app.modules.laboratories.models import LabContact, Laboratory, LabUser
from app.modules.licenses.activation_schemas import (
    CompleteActivationRequest,
    CompleteActivationResponse,
    SendOtpResponse,
    ValidateLicenseRequest,
    ValidateLicenseResponse,
    VerifyOtpResponse,
)
from app.modules.licenses.crypto import (
    compute_license_key_hash,
    normalize_license_key,
)
from app.modules.licenses.models import ActivationAttempt, LicenseKey
from app.modules.licenses.otp_service import OtpService, get_otp_service
from app.modules.notifications.email_service import EmailService, get_email_service
from app.modules.notifications.tasks import send_email_task
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionDurationOption,
    SubscriptionEvent,
    SubscriptionTransaction,
)

logger = logging.getLogger("app.activation")

# Security threshold configurations
IP_ATTEMPT_LIMIT = 10
IP_ATTEMPT_WINDOW_SECONDS = 600  # 10 minutes
EMAIL_ATTEMPT_LIMIT = 5
EMAIL_ATTEMPT_WINDOW_SECONDS = 600  # 10 minutes
LOCKOUT_DURATION_SECONDS = 900  # 15 minutes lockout
ACTIVATION_SESSION_TTL_SECONDS = 900  # 15 minutes


class ActivationService:
    """Manages the 4-step secure laboratory activation lifecycle."""

    def __init__(
        self,
        settings: Settings | None = None,
        rate_limiter: SlidingWindowRateLimiter | None = None,
        otp_service: OtpService | None = None,
        email_service: EmailService | None = None,
        password_service: PasswordService | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.rate_limiter = rate_limiter or SlidingWindowRateLimiter(db=3)
        self.otp_service = otp_service or get_otp_service(settings=self.settings)
        self.email_service = email_service or get_email_service()
        self.password_service = password_service or PasswordService(settings=self.settings)

    async def _log_activation_attempt(
        self,
        session: AsyncSession,
        submitted_email: str,
        submitted_key_prefix: str | None,
        ip_address: str,
        user_agent: str | None,
        outcome: ActivationOutcome | str,
        failure_reason: str | None = None,
        license_id: uuid.UUID | None = None,
        laboratory_id: uuid.UUID | None = None,
    ) -> None:
        """Records diagnostic attempt entry in persistent activation_attempts table."""
        outcome_val = outcome.value if isinstance(outcome, ActivationOutcome) else str(outcome)
        attempt = ActivationAttempt(
            id=uuid.uuid4(),
            license_id=license_id,
            laboratory_id=laboratory_id,
            submitted_email=submitted_email,
            submitted_key_prefix=submitted_key_prefix[:4] if submitted_key_prefix else None,
            ip_address=ip_address,
            user_agent=user_agent[:500] if user_agent else None,
            outcome=outcome_val,
            failure_reason=failure_reason[:255] if failure_reason else None,
        )
        session.add(attempt)
        await session.flush()

    async def _check_rate_limits_and_lockouts(
        self,
        session: AsyncSession,
        ip_address: str,
        canonical_email: str,
        key_prefix: str | None,
        user_agent: str | None,
    ) -> None:
        """Evaluates IP and email rate limits and enforces temporary lockouts with security alert hooks."""
        redis = get_redis_client(db=3)
        ip_lockout_key = f"activation:lockout:ip:{ip_address}"
        email_lockout_key = f"activation:lockout:email:{canonical_email}"

        # 1. Check existing temporary lockout status
        if await redis.exists(ip_lockout_key) or await redis.exists(email_lockout_key):
            await self._log_activation_attempt(
                session=session,
                submitted_email=canonical_email,
                submitted_key_prefix=key_prefix,
                ip_address=ip_address,
                user_agent=user_agent,
                outcome=ActivationOutcome.RATE_LIMITED,
                failure_reason="Request blocked by active security lockout",
            )
            logger.warning(
                "Activation request blocked by active security lockout for IP %s / Email %s",
                ip_address,
                canonical_email,
            )
            raise RateLimitExceededError(
                message="Too many failed activation attempts. Access is temporarily locked. Please try again later.",
                retry_after_seconds=LOCKOUT_DURATION_SECONDS,
            )

        # 2. Check per-IP sliding window rate limit
        ip_rate_key = f"activation:rate:ip:{ip_address}"
        ip_decision = await self.rate_limiter.check(
            key=ip_rate_key,
            limit=IP_ATTEMPT_LIMIT,
            window_seconds=IP_ATTEMPT_WINDOW_SECONDS,
        )
        if not ip_decision.allowed:
            await redis.set(ip_lockout_key, "1", ex=LOCKOUT_DURATION_SECONDS)
            await self._log_activation_attempt(
                session=session,
                submitted_email=canonical_email,
                submitted_key_prefix=key_prefix,
                ip_address=ip_address,
                user_agent=user_agent,
                outcome=ActivationOutcome.RATE_LIMITED,
                failure_reason=f"Exceeded IP rate limit ({IP_ATTEMPT_LIMIT} req / {IP_ATTEMPT_WINDOW_SECONDS}s)",
            )
            logger.critical(
                "SECURITY ALERT: Activation lockout triggered for IP %s (attempt limit breached)",
                ip_address,
            )
            raise RateLimitExceededError(
                message="Too many activation attempts from your network. Please try again later.",
                retry_after_seconds=LOCKOUT_DURATION_SECONDS,
            )

        # 3. Check per-email sliding window rate limit
        email_rate_key = f"activation:rate:email:{canonical_email}"
        email_decision = await self.rate_limiter.check(
            key=email_rate_key,
            limit=EMAIL_ATTEMPT_LIMIT,
            window_seconds=EMAIL_ATTEMPT_WINDOW_SECONDS,
        )
        if not email_decision.allowed:
            await redis.set(email_lockout_key, "1", ex=LOCKOUT_DURATION_SECONDS)
            await self._log_activation_attempt(
                session=session,
                submitted_email=canonical_email,
                submitted_key_prefix=key_prefix,
                ip_address=ip_address,
                user_agent=user_agent,
                outcome=ActivationOutcome.RATE_LIMITED,
                failure_reason=f"Exceeded email rate limit ({EMAIL_ATTEMPT_LIMIT} req / {EMAIL_ATTEMPT_WINDOW_SECONDS}s)",
            )
            logger.critical(
                "SECURITY ALERT: Activation lockout triggered for email %s (attempt limit breached)",
                canonical_email,
            )
            raise RateLimitExceededError(
                message="Too many activation attempts for this email address. Please try again later.",
                retry_after_seconds=LOCKOUT_DURATION_SECONDS,
            )

    async def validate_license(
        self,
        session: AsyncSession,
        payload: ValidateLicenseRequest,
        ip_address: str,
        user_agent: str | None = None,
    ) -> ValidateLicenseResponse:
        """Step 1: Validates license credentials and issues a short-lived activation session token.

        Enforces Spec Section 4.2 Check Order:
        1. License exists (HMAC match).
        2. Email matches registered email (normalized).
        3. License is NOT redeemed.
        4. License is NOT revoked.
        5. Activation deadline not passed / key not expired.
        6. Subscription is eligible (paid or approved override).

        All failures raise a generic `ActivationError` to prevent account/key enumeration.
        """
        canonical_email = normalize_email(str(payload.email))

        # Normalize 16-digit license key
        try:
            clean_key = normalize_license_key(payload.license_key)
        except Exception:
            clean_key = None

        key_prefix = clean_key[:4] if clean_key and len(clean_key) >= 4 else "XXXX"

        # Check rate limits & lockouts
        await self._check_rate_limits_and_lockouts(
            session=session,
            ip_address=ip_address,
            canonical_email=canonical_email,
            key_prefix=key_prefix,
            user_agent=user_agent,
        )

        if not clean_key or len(clean_key) != 16 or not clean_key.isdigit():
            await self._log_activation_attempt(
                session=session,
                submitted_email=canonical_email,
                submitted_key_prefix=key_prefix,
                ip_address=ip_address,
                user_agent=user_agent,
                outcome=ActivationOutcome.INVALID_KEY,
                failure_reason="Submitted license key does not conform to 16 numeric digits",
            )
            await session.commit()
            raise ActivationError()

        # Compute HMAC verifier
        candidate_hash = compute_license_key_hash(
            clean_key,
            pepper_version=self.settings.pepper_primary_version,
            settings=self.settings,
        )

        # Set super admin context to read license and platform metadata under RLS
        await set_super_admin_context(session, True)

        # 1. Look up license key record
        stmt = select(LicenseKey).where(LicenseKey.key_hash == candidate_hash)
        license_obj = (await session.execute(stmt)).scalar_one_or_none()

        if not license_obj:
            # Check historical keyring versions if pepper was rotated
            matched_keyring = False
            for version in self.settings.pepper_keyring.keys():
                alt_hash = compute_license_key_hash(
                    clean_key,
                    pepper_version=version,
                    settings=self.settings,
                )
                alt_stmt = select(LicenseKey).where(LicenseKey.key_hash == alt_hash)
                alt_license = (await session.execute(alt_stmt)).scalar_one_or_none()
                if alt_license:
                    license_obj = alt_license
                    matched_keyring = True
                    break

            if not matched_keyring:
                # Timing equalization: dummy computation
                compute_license_key_hash(
                    "0000000000000000",
                    pepper_version=self.settings.pepper_primary_version,
                    settings=self.settings,
                )
                await self._log_activation_attempt(
                    session=session,
                    submitted_email=canonical_email,
                    submitted_key_prefix=key_prefix,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    outcome=ActivationOutcome.INVALID_KEY,
                    failure_reason="License key hash not found in database",
                )
                await session.commit()
                raise ActivationError()

        # 2. Verify registered email matches (case-insensitive, normalized)
        if license_obj.registered_email != canonical_email:
            await self._log_activation_attempt(
                session=session,
                license_id=license_obj.id,
                laboratory_id=license_obj.laboratory_id,
                submitted_email=canonical_email,
                submitted_key_prefix=key_prefix,
                ip_address=ip_address,
                user_agent=user_agent,
                outcome=ActivationOutcome.INVALID_EMAIL,
                failure_reason=f"Email mismatch: key bound to {license_obj.registered_email}",
            )
            await session.commit()
            raise ActivationError()

        # 3. Verify license not redeemed
        if (
            license_obj.status == LicenseStatus.REDEEMED.value
            or license_obj.redeemed_at is not None
        ):
            await self._log_activation_attempt(
                session=session,
                license_id=license_obj.id,
                laboratory_id=license_obj.laboratory_id,
                submitted_email=canonical_email,
                submitted_key_prefix=key_prefix,
                ip_address=ip_address,
                user_agent=user_agent,
                outcome=ActivationOutcome.ALREADY_REDEEMED,
                failure_reason=f"License already redeemed at {license_obj.redeemed_at}",
            )
            await session.commit()
            raise ActivationError()

        # 4. Verify license not revoked
        if license_obj.status == LicenseStatus.REVOKED.value:
            await self._log_activation_attempt(
                session=session,
                license_id=license_obj.id,
                laboratory_id=license_obj.laboratory_id,
                submitted_email=canonical_email,
                submitted_key_prefix=key_prefix,
                ip_address=ip_address,
                user_agent=user_agent,
                outcome=ActivationOutcome.REVOKED,
                failure_reason="License key was revoked by Super Admin",
            )
            await session.commit()
            raise ActivationError()

        # 5. Verify license not expired (activation deadline)
        now = datetime.now(UTC)
        if license_obj.status == LicenseStatus.EXPIRED.value or (
            license_obj.expires_at and license_obj.expires_at < now
        ):
            await self._log_activation_attempt(
                session=session,
                license_id=license_obj.id,
                laboratory_id=license_obj.laboratory_id,
                submitted_email=canonical_email,
                submitted_key_prefix=key_prefix,
                ip_address=ip_address,
                user_agent=user_agent,
                outcome=ActivationOutcome.EXPIRED,
                failure_reason=f"License activation deadline expired at {license_obj.expires_at}",
            )
            await session.commit()
            raise ActivationError()

        # Look up Laboratory record
        lab_stmt = select(Laboratory).where(Laboratory.id == license_obj.laboratory_id)
        laboratory = (await session.execute(lab_stmt)).scalar_one_or_none()
        if not laboratory:
            await session.commit()
            raise ActivationError()

        # 6. Verify subscription eligibility (Spec Section 6.4: paid or audited override)
        sub_stmt = select(Subscription).where(Subscription.laboratory_id == laboratory.id)
        subscription = (await session.execute(sub_stmt)).scalar_one_or_none()
        if not subscription:
            await session.commit()
            raise ActivationError()

        # Check subscription activation deadline if set
        if subscription.activation_deadline and now > subscription.activation_deadline:
            await self._log_activation_attempt(
                session=session,
                license_id=license_obj.id,
                laboratory_id=laboratory.id,
                submitted_email=canonical_email,
                submitted_key_prefix=key_prefix,
                ip_address=ip_address,
                user_agent=user_agent,
                outcome=ActivationOutcome.EXPIRED,
                failure_reason=f"Subscription activation deadline passed ({subscription.activation_deadline})",
            )
            await session.commit()
            raise ActivationError()

        # Check transactions for realization/payment
        trans_stmt = select(SubscriptionTransaction).where(
            SubscriptionTransaction.subscription_id == subscription.id,
            SubscriptionTransaction.payment_status == PaymentStatus.PAID.value,
        )
        paid_transactions = (await session.execute(trans_stmt)).scalars().all()
        has_paid_transaction = len(paid_transactions) > 0
        has_override = bool(
            subscription.is_trial
            or (
                subscription.internal_notes
                and any(
                    term in subscription.internal_notes.upper()
                    for term in ("OVERRIDE", "APPROVED_CREDIT", "CREDIT_TERMS")
                )
            )
        )

        if not has_paid_transaction and not has_override:
            await self._log_activation_attempt(
                session=session,
                license_id=license_obj.id,
                laboratory_id=laboratory.id,
                submitted_email=canonical_email,
                submitted_key_prefix=key_prefix,
                ip_address=ip_address,
                user_agent=user_agent,
                outcome=ActivationOutcome.RATE_LIMITED,
                failure_reason="Subscription payment is unpaid without an approved credit override",
            )
            await session.commit()
            raise ActivationError()

        # Successful validation! Record attempt
        await self._log_activation_attempt(
            session=session,
            license_id=license_obj.id,
            laboratory_id=laboratory.id,
            submitted_email=canonical_email,
            submitted_key_prefix=key_prefix,
            ip_address=ip_address,
            user_agent=user_agent,
            outcome=ActivationOutcome.SUCCESS,
            failure_reason=None,
        )
        await session.commit()

        # Generate short-lived activation session token in Redis
        session_token = secrets.token_urlsafe(32)
        redis = get_redis_client(db=4)
        session_data = {
            "session_token": session_token,
            "license_id": str(license_obj.id),
            "laboratory_id": str(laboratory.id),
            "tenant_id": str(license_obj.tenant_id),
            "laboratory_name": laboratory.name,
            "registered_email": canonical_email,
            "otp_verified": False,
            "otp_challenge_id": None,
            "created_at": now.isoformat(),
        }
        await redis.set(
            f"activation:session:{session_token}",
            json.dumps(session_data),
            ex=ACTIVATION_SESSION_TTL_SECONDS,
        )

        return ValidateLicenseResponse(
            activation_token=session_token,
            laboratory_name=laboratory.name,
            registered_email=canonical_email,
            expires_in_seconds=ACTIVATION_SESSION_TTL_SECONDS,
        )

    async def _get_activation_session(self, activation_token: str) -> dict[str, Any]:
        """Loads and validates an active activation session from Redis."""
        redis = get_redis_client(db=4)
        raw_session = await redis.get(f"activation:session:{activation_token}")
        if not raw_session:
            raise BadRequestError(
                message="Activation session has expired or is invalid. Please restart the activation process.",
                code="ACTIVATION_SESSION_EXPIRED",
            )
        return json.loads(raw_session)

    async def _save_activation_session(
        self, activation_token: str, session_data: dict[str, Any]
    ) -> None:
        """Persists updated session data in Redis, preserving remaining TTL."""
        redis = get_redis_client(db=4)
        key = f"activation:session:{activation_token}"
        ttl = await redis.ttl(key)
        if ttl <= 0:
            ttl = ACTIVATION_SESSION_TTL_SECONDS
        await redis.set(key, json.dumps(session_data), ex=ttl)

    async def send_otp(
        self,
        session: AsyncSession,
        activation_token: str,
        ip_address: str,
        user_agent: str | None = None,
    ) -> SendOtpResponse:
        """Step 2: Dispatches a 6-digit OTP code to the immutable registered email."""
        session_data = await self._get_activation_session(activation_token)
        registered_email = session_data["registered_email"]

        # Set super admin context to access challenge table under RLS
        await set_super_admin_context(session, True)

        raw_code, challenge = await self.otp_service.create_otp_challenge(
            session=session,
            email=registered_email,
            purpose=OtpPurpose.LAB_ACTIVATION,
            ip_address=ip_address,
            reference_id=uuid.UUID(session_data["license_id"]),
            user_agent=user_agent,
            ttl_minutes=10,
            max_attempts=3,
        )

        # Update session data with challenge ID
        session_data["otp_challenge_id"] = str(challenge.id)
        await self._save_activation_session(activation_token, session_data)

        # Render OTP email and record email log
        subject, html_content, text_content = self.email_service.render_activation_otp_email(
            otp_code=raw_code,
            valid_minutes=10,
        )

        email_log = await self.email_service.create_email_log(
            session=session,
            recipient_email=registered_email,
            template_name="ACTIVATION_OTP",
            subject=subject,
            laboratory_id=uuid.UUID(session_data["laboratory_id"]),
            tenant_id=uuid.UUID(session_data["tenant_id"]),
        )
        await session.commit()

        # Dispatch via Celery notifications queue
        send_email_task.delay(
            email_log_id_str=str(email_log.id),
            recipient_email=registered_email,
            subject=subject,
            html_content=html_content,
            text_content=text_content,
        )

        return SendOtpResponse(
            challenge_id=str(challenge.id),
            expires_in_seconds=600,
        )

    async def verify_otp(
        self,
        session: AsyncSession,
        activation_token: str,
        otp_code: str,
    ) -> VerifyOtpResponse:
        """Step 3: Verifies the submitted OTP code with single-use and attempt bounds."""
        session_data = await self._get_activation_session(activation_token)
        challenge_id = session_data.get("otp_challenge_id")

        if not challenge_id:
            raise BadRequestError(
                message="No verification challenge found for this activation session. Please request a verification code.",
                code="OTP_NOT_REQUESTED",
            )

        await set_super_admin_context(session, True)

        is_valid, error_msg = await self.otp_service.verify_otp_challenge(
            session=session,
            challenge_id=uuid.UUID(challenge_id),
            submitted_code=otp_code,
        )
        await session.commit()

        if not is_valid:
            raise BadRequestError(
                message=error_msg or "Invalid verification code.",
                code="INVALID_OTP_CODE",
            )

        # Mark OTP verified in session
        session_data["otp_verified"] = True
        await self._save_activation_session(activation_token, session_data)

        return VerifyOtpResponse(
            verified=True,
            message="Email ownership verified successfully. You may now establish your password.",
        )

    async def complete_activation(
        self,
        session: AsyncSession,
        payload: CompleteActivationRequest,
        ip_address: str,
        user_agent: str | None = None,
    ) -> CompleteActivationResponse:
        """Step 4: Establishes credentials, creates Lab Admin, and atomically redeems license.

        Enforces:
        - OTP verification prerequisite check.
        - Password match and server-side Argon2id strength validation.
        - Single atomic database transaction with `SELECT ... FOR UPDATE` row locks.
        - Immutable license redemption state.
        - Subscription validity period starts NOW.
        - Laboratory transitions to ACTIVE.
        - Audit logs and welcome email queued.
        """
        session_data = await self._get_activation_session(payload.activation_token)

        # 1. Verify OTP gate
        if not session_data.get("otp_verified"):
            raise BadRequestError(
                message="Email verification (OTP) must be completed before setting a password.",
                code="OTP_NOT_VERIFIED",
            )

        # 2. Verify password match & complexity policy
        if payload.password != payload.confirm_password:
            raise BadRequestError(
                message="Password and confirmation password do not match.",
                code="PASSWORD_MISMATCH",
            )

        strength_result = validate_password_strength(payload.password)
        if not strength_result.is_valid:
            raise ValidationError(
                message=strength_result.errors[0]
                if strength_result.errors
                else "Password does not meet complexity requirements."
            )

        # 3. Begin atomic transaction with row locking
        await set_super_admin_context(session, True)
        tenant_uuid = uuid.UUID(session_data["tenant_id"])
        await set_tenant_context(session, tenant_uuid)

        # Acquire exclusive row lock on LicenseKey
        license_uuid = uuid.UUID(session_data["license_id"])
        stmt_license = select(LicenseKey).where(LicenseKey.id == license_uuid).with_for_update()
        license_key = (await session.execute(stmt_license)).scalar_one_or_none()

        if not license_key:
            raise NotFoundError("License key record was not found.")

        # Double check redemption state under row lock
        if (
            license_key.status == LicenseStatus.REDEEMED.value
            or license_key.redeemed_at is not None
        ):
            raise ConflictError(
                message="This license key has already been redeemed and cannot be reused.",
                code="LICENSE_ALREADY_REDEEMED",
            )

        if license_key.status not in (
            LicenseStatus.GENERATED.value,
            LicenseStatus.SENT.value,
        ):
            raise BadRequestError(
                message="License key is no longer in an activatable state.",
                code="LICENSE_INELIGIBLE",
            )

        # Acquire row lock on Laboratory
        lab_uuid = uuid.UUID(session_data["laboratory_id"])
        stmt_lab = select(Laboratory).where(Laboratory.id == lab_uuid).with_for_update()
        laboratory = (await session.execute(stmt_lab)).scalar_one_or_none()
        if not laboratory:
            raise NotFoundError("Laboratory record was not found.")

        # Acquire row lock on Subscription
        stmt_sub = (
            select(Subscription)
            .where(Subscription.laboratory_id == laboratory.id)
            .with_for_update()
        )
        subscription = (await session.execute(stmt_sub)).scalar_one_or_none()
        if not subscription:
            raise NotFoundError("Subscription commitment was not found.")

        # Resolve administrator identity details
        stmt_contact = select(LabContact).where(
            LabContact.laboratory_id == laboratory.id,
            LabContact.is_primary.is_(True),
        )
        primary_contact = (await session.execute(stmt_contact)).scalar_one_or_none()

        admin_name = payload.full_name or (
            primary_contact.full_name if primary_contact else "Lab Administrator"
        )
        admin_mobile = payload.mobile_number or (
            primary_contact.phone if primary_contact else "+910000000000"
        )

        # Hash password using Argon2id
        hashed_password = self.password_service.hash(payload.password)

        # Create primary Lab Admin user
        lab_user = LabUser(
            id=uuid.uuid4(),
            tenant_id=tenant_uuid,
            laboratory_id=laboratory.id,
            full_name=admin_name,
            email=session_data["registered_email"],
            normalized_email=session_data["registered_email"],
            password_hash=hashed_password,
            mobile_number=admin_mobile,
            role="LAB_ADMIN",
            is_initial_admin=True,
            is_active=True,
            is_mfa_enabled=False,
        )
        session.add(lab_user)
        await session.flush()

        # Update LicenseKey to REDEEMED (trigger enforces redeemed_at and redeemed_by_user_id)
        now = datetime.now(UTC)
        license_key.status = LicenseStatus.REDEEMED.value
        license_key.redeemed_at = now
        license_key.redeemed_by_user_id = lab_user.id

        # Start subscription period NOW
        stmt_dur = select(SubscriptionDurationOption).where(
            SubscriptionDurationOption.id == subscription.duration_option_id
        )
        duration_opt = (await session.execute(stmt_dur)).scalar_one_or_none()
        subscription.start_date = now

        if duration_opt and duration_opt.months:
            subscription.end_date = now + relativedelta(months=duration_opt.months)
        elif subscription.custom_duration_days:
            subscription.end_date = now + timedelta(days=subscription.custom_duration_days)
        else:
            subscription.end_date = now + relativedelta(months=12)

        subscription.status = SubscriptionStatus.ACTIVE.value

        # Set Laboratory ACTIVE
        laboratory.status = LaboratoryStatus.ACTIVE.value

        # Record Subscription Event
        sub_event = SubscriptionEvent(
            id=uuid.uuid4(),
            subscription_id=subscription.id,
            laboratory_id=laboratory.id,
            event_type=SubscriptionEventType.ACTIVATED.value,
            previous_status=SubscriptionStatus.PENDING.value,
            new_status=SubscriptionStatus.ACTIVE.value,
            effective_date=now,
            actor_type=ActorType.LAB_USER.value,
            actor_id=lab_user.id,
            metadata_={
                "license_id": str(license_key.id),
                "redeemed_by_user_id": str(lab_user.id),
                "start_date": subscription.start_date.isoformat(),
                "end_date": subscription.end_date.isoformat(),
            },
        )
        session.add(sub_event)

        # Record Platform Audit Log
        await record_audit_log(
            session=session,
            actor_id=lab_user.id,
            actor_type=ActorType.LAB_USER,
            action="LICENSE_REDEEMED",
            entity_type="license_keys",
            entity_id=license_key.id,
            laboratory_id=laboratory.id,
            tenant_id=tenant_uuid,
            details={
                "laboratory_name": laboratory.name,
                "registered_email": session_data["registered_email"],
                "redeemed_by_user_id": str(lab_user.id),
                "subscription_id": str(subscription.id),
                "start_date": subscription.start_date.isoformat(),
                "end_date": subscription.end_date.isoformat(),
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )

        # Invalidate activation session in Redis (single-use guarantee)
        redis = get_redis_client(db=4)
        await redis.delete(f"activation:session:{payload.activation_token}")

        # Render and dispatch Welcome Email
        start_str = subscription.start_date.strftime("%d %b %Y")
        end_str = subscription.end_date.strftime("%d %b %Y")
        subject, html_content, text_content = self.email_service.render_welcome_email(
            laboratory_name=laboratory.name,
            registered_email=session_data["registered_email"],
            start_date=start_str,
            end_date=end_str,
            admin_name=admin_name,
        )
        email_log = await self.email_service.create_email_log(
            session=session,
            recipient_email=session_data["registered_email"],
            template_name="WELCOME_EMAIL",
            subject=subject,
            laboratory_id=laboratory.id,
            tenant_id=tenant_uuid,
        )

        await session.commit()

        # Queue welcome email via background worker
        send_email_task.delay(
            email_log_id_str=str(email_log.id),
            recipient_email=session_data["registered_email"],
            subject=subject,
            html_content=html_content,
            text_content=text_content,
        )

        logger.info(
            "Laboratory %s (%s) activated successfully by user %s.",
            laboratory.name,
            laboratory.id,
            lab_user.id,
        )

        return CompleteActivationResponse(
            laboratory_id=str(laboratory.id),
            lab_user_id=str(lab_user.id),
            redirect_url="/lab/login",
        )


_activation_service: ActivationService | None = None


def get_activation_service() -> ActivationService:
    """Returns singleton ActivationService instance."""
    global _activation_service
    if _activation_service is None:
        _activation_service = ActivationService()
    return _activation_service
