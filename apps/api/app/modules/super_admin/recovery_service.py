"""Business Service Layer for Controlled Laboratory Administrator Identity Recovery."""

import hashlib
import hmac
import json
import secrets
import string
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.audit import record_audit_log
from app.core.exceptions import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)
from app.core.security.password import PasswordService
from app.infrastructure.db.rls import set_super_admin_context
from app.infrastructure.redis.client import get_redis_client
from app.modules.common.enums import ActorType, EmailLogStatus
from app.modules.laboratories.auth_service import get_lab_auth_service
from app.modules.laboratories.models import Laboratory, LabUser
from app.modules.licenses.models import EmailLog, LicenseKey, RefreshSession
from app.modules.notifications.email_service import get_email_service
from app.modules.notifications.tasks import send_email_task
from app.modules.platform.models import PlatformAdmin
from app.modules.super_admin.confirmation import verify_admin_action_confirmation
from app.modules.super_admin.recovery_schemas import (
    IdentityRecoveryCompleteRequest,
    IdentityRecoveryCompleteResponse,
    IdentityRecoveryInitiateRequest,
    IdentityRecoveryInitiateResponse,
)

RECOVERY_REDIS_DB = 0
RECOVERY_KEY_PREFIX = "recovery:challenge:"
RECOVERY_TTL_SECONDS = 900  # 15 minutes


class IdentityRecoveryService:
    """Orchestrates controlled administrator identity transfer under strict multi-party authorization."""

    async def initiate_recovery(
        self,
        db: AsyncSession,
        lab_id: uuid.UUID,
        payload: IdentityRecoveryInitiateRequest,
        current_admin: PlatformAdmin,
        client_ip: str | None = None,
        user_agent: str | None = None,
        correlation_id: str | None = None,
    ) -> IdentityRecoveryInitiateResponse:
        # 1. Secondary confirmation for initiating Super Admin
        verify_admin_action_confirmation(
            admin=current_admin,
            confirmation_password=payload.confirmation_password,
            confirmation_mfa_code=payload.confirmation_mfa_code,
        )

        await set_super_admin_context(db, True)

        # 2. Query target laboratory
        query = (
            select(Laboratory)
            .options(
                selectinload(Laboratory.tenant),
                selectinload(Laboratory.contacts),
            )
            .where(Laboratory.id == lab_id)
        )
        res = await db.execute(query)
        lab = res.scalar_one_or_none()
        if not lab:
            raise NotFoundError(f"Laboratory with ID '{lab_id}' was not found.")

        old_email = lab.official_email
        if payload.new_email.lower() == old_email.lower():
            raise BadRequestError(
                "New email address cannot be identical to current registered email."
            )

        # 3. Check email uniqueness against other laboratories and lab users
        dup_lab = await db.execute(
            select(Laboratory.id).where(
                func.lower(Laboratory.official_email) == func.lower(payload.new_email),
                Laboratory.id != lab.id,
            )
        )
        if dup_lab.scalar_one_or_none():
            raise ConflictError(
                "The specified email address is already registered to another laboratory."
            )

        dup_user = await db.execute(
            select(LabUser.id).where(
                LabUser.normalized_email == payload.new_email.lower(),
                LabUser.tenant_id != (lab.tenant.id if lab.tenant else None),
            )
        )
        if dup_user.scalar_one_or_none():
            raise ConflictError(
                "The specified email address is already registered to another user."
            )

        # 4. Generate 6-digit cryptographic OTP
        otp_code = "".join(secrets.choice(string.digits) for _ in range(6))
        otp_hash = hashlib.sha256(otp_code.encode("utf-8")).hexdigest()

        # 5. Store challenge in Redis
        challenge_data = {
            "laboratory_id": str(lab.id),
            "old_email": old_email,
            "new_email": payload.new_email,
            "otp_hash": otp_hash,
            "initiating_admin_id": str(current_admin.id),
            "reason": payload.reason,
            "created_at": datetime.now(UTC).isoformat(),
        }

        redis_client = get_redis_client(db=RECOVERY_REDIS_DB)
        redis_key = f"{RECOVERY_KEY_PREFIX}{lab.id}"
        await redis_client.set(
            redis_key,
            json.dumps(challenge_data),
            ex=RECOVERY_TTL_SECONDS,
        )

        # 6. Dispatch OTP to the new email address
        email_service = get_email_service()
        subject, html_body, text_body = email_service.render_identity_recovery_otp_email(
            laboratory_name=lab.name,
            new_email=payload.new_email,
            otp_code=otp_code,
            valid_minutes=15,
        )
        email_log = EmailLog(
            id=uuid.uuid4(),
            laboratory_id=lab.id,
            tenant_id=lab.tenant.id if lab.tenant else None,
            recipient_email=payload.new_email,
            template_name="IDENTITY_RECOVERY_OTP",
            subject=subject,
            status=EmailLogStatus.QUEUED.value,
            retry_count=0,
        )
        db.add(email_log)
        await db.commit()

        send_email_task.delay(
            email_log_id_str=str(email_log.id),
            recipient_email=payload.new_email,
            subject=subject,
            html_content=html_body,
            text_content=text_body,
        )

        # 7. Record Audit Log
        await record_audit_log(
            session=db,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=current_admin.id,
            action="IDENTITY_RECOVERY_INITIATED",
            entity_type="laboratory",
            entity_id=str(lab.id),
            tenant_id=lab.tenant.id if lab.tenant else None,
            laboratory_id=lab.id,
            ip_address=client_ip,
            user_agent=user_agent,
            request_id=correlation_id,
            details={
                "previous_email": old_email,
                "new_email": payload.new_email,
                "reason": payload.reason,
            },
        )
        await db.commit()

        return IdentityRecoveryInitiateResponse(
            message="Verification code sent to the requested new email address.",
            laboratory_id=lab.id,
            new_email=payload.new_email,
            expires_in_seconds=RECOVERY_TTL_SECONDS,
        )

    async def complete_recovery(
        self,
        db: AsyncSession,
        lab_id: uuid.UUID,
        payload: IdentityRecoveryCompleteRequest,
        current_admin: PlatformAdmin,
        client_ip: str | None = None,
        user_agent: str | None = None,
        correlation_id: str | None = None,
    ) -> IdentityRecoveryCompleteResponse:
        # 1. Secondary confirmation for initiating Super Admin
        verify_admin_action_confirmation(
            admin=current_admin,
            confirmation_password=payload.confirmation_password,
            confirmation_mfa_code=payload.confirmation_mfa_code,
        )

        # 2. Two-Person Rule: Second person must not be the current admin
        if payload.second_person_admin_email.lower() == current_admin.email.lower():
            raise ForbiddenError(
                message="Two-person authorization violation: Second authorizing administrator must be a distinct person.",
                code="TWO_PERSON_RULE_VIOLATION",
            )

        # 3. Retrieve challenge from Redis
        redis_client = get_redis_client(db=RECOVERY_REDIS_DB)
        redis_key = f"{RECOVERY_KEY_PREFIX}{lab_id}"
        challenge_raw = await redis_client.get(redis_key)
        if not challenge_raw:
            raise BadRequestError(
                message="No active identity recovery request found for this laboratory or the challenge has expired.",
                code="RECOVERY_CHALLENGE_EXPIRED",
            )

        challenge = json.loads(challenge_raw)
        new_email = challenge["new_email"]
        old_email = challenge["old_email"]

        # 4. Verify OTP code
        provided_hash = hashlib.sha256(payload.otp_code.encode("utf-8")).hexdigest()
        if not hmac.compare_digest(provided_hash, challenge["otp_hash"]):
            raise BadRequestError(
                message="Invalid verification code provided.",
                code="INVALID_OTP",
            )

        await set_super_admin_context(db, True)

        # 5. Verify Second-Person Administrator credentials and permissions
        second_admin_query = (
            select(PlatformAdmin)
            .options(selectinload(PlatformAdmin.role))
            .where(
                func.lower(PlatformAdmin.email) == payload.second_person_admin_email.lower(),
                PlatformAdmin.is_active.is_(True),
            )
        )
        second_admin_res = await db.execute(second_admin_query)
        second_admin = second_admin_res.scalar_one_or_none()

        if not second_admin:
            raise UnauthorizedError(
                "Authorizing second-person administrator not found or account is deactivated."
            )

        if second_admin.id == current_admin.id:
            raise ForbiddenError(
                "Second administrator cannot be identical to initiating administrator."
            )

        if not PasswordService.verify_password(
            payload.second_person_password, second_admin.password_hash
        ):
            raise UnauthorizedError("Invalid credentials for second authorizing administrator.")

        second_role = second_admin.role
        second_permissions = (
            second_role.permissions if second_role and second_role.permissions else []
        )
        has_privilege = (
            "*" in second_permissions
            or "identity:recover" in second_permissions
            or (second_role and second_role.name.upper() in ("SUPER_ADMIN", "SUPER ADMIN"))
        )
        if not has_privilege:
            raise ForbiddenError(
                "Authorizing second administrator lacks required high-privilege authorization."
            )

        # 6. Fetch target laboratory
        lab_query = (
            select(Laboratory)
            .options(
                selectinload(Laboratory.tenant),
                selectinload(Laboratory.contacts),
            )
            .where(Laboratory.id == lab_id)
        )
        lab = (await db.execute(lab_query)).scalar_one_or_none()
        if not lab:
            raise NotFoundError(f"Laboratory with ID '{lab_id}' was not found.")

        # 7. INVARIANT ASSERTION: Snapshot license_keys state before update
        license_snapshot_before = (
            await db.execute(
                select(LicenseKey.id, LicenseKey.status, LicenseKey.key_hash).where(
                    LicenseKey.laboratory_id == lab.id
                )
            )
        ).all()

        # 8. Apply Identity Update
        lab.official_email = new_email

        # Update primary contact email
        primary_contact = next((c for c in lab.contacts if c.is_primary), None)
        if primary_contact:
            primary_contact.email = new_email

        # Update lab admin user
        if lab.tenant:
            lab_user_query = select(LabUser).where(LabUser.tenant_id == lab.tenant.id)
            users_res = await db.execute(lab_user_query)
            lab_users = users_res.scalars().all()
            for u in lab_users:
                if u.email.lower() == old_email.lower() or u.is_initial_admin:
                    u.email = new_email
                    u.normalized_email = new_email.lower()

            # Revoke all active sessions for the tenant
            await db.execute(
                update(RefreshSession)
                .where(
                    RefreshSession.tenant_id == lab.tenant.id,
                    RefreshSession.is_revoked.is_(False),
                )
                .values(
                    is_revoked=True,
                )
            )

            # Invalidate gatekeeper cache immediately
            auth_service = get_lab_auth_service()
            await auth_service.invalidate_tenant_gatekeeper_cache(lab.tenant.id)

        # 9. INVARIANT VERIFICATION: Ensure license_keys table was completely untouched
        license_snapshot_after = (
            await db.execute(
                select(LicenseKey.id, LicenseKey.status, LicenseKey.key_hash).where(
                    LicenseKey.laboratory_id == lab.id
                )
            )
        ).all()

        if license_snapshot_before != license_snapshot_after:
            raise RuntimeError(
                "CRITICAL INVARIANT VIOLATION: Identity recovery mutated license_keys state!"
            )

        # 10. Audit Log
        completed_at = datetime.now(UTC)
        await record_audit_log(
            session=db,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=current_admin.id,
            action="LAB_IDENTITY_RECOVERED",
            entity_type="laboratory",
            entity_id=str(lab.id),
            tenant_id=lab.tenant.id if lab.tenant else None,
            laboratory_id=lab.id,
            ip_address=client_ip,
            user_agent=user_agent,
            request_id=correlation_id,
            details={
                "previous_email": old_email,
                "new_email": new_email,
                "initiating_admin_id": str(current_admin.id),
                "authorizing_admin_id": str(second_admin.id),
                "reason": challenge.get("reason"),
            },
        )

        await db.commit()

        # 11. Delete Redis challenge key
        await redis_client.delete(redis_key)

        # 12. Send completion email notifications
        email_service = get_email_service()
        subject, html_body, text_body = email_service.render_identity_recovery_complete_email(
            laboratory_name=lab.name,
            old_email=old_email,
            new_email=new_email,
            updated_at=completed_at.strftime("%Y-%m-%d %H:%M:%S UTC"),
        )
        email_log = EmailLog(
            id=uuid.uuid4(),
            laboratory_id=lab.id,
            tenant_id=lab.tenant.id if lab.tenant else None,
            recipient_email=new_email,
            template_name="IDENTITY_RECOVERY_COMPLETE",
            subject=subject,
            status=EmailLogStatus.QUEUED.value,
            retry_count=0,
        )
        db.add(email_log)
        await db.commit()

        send_email_task.delay(
            email_log_id_str=str(email_log.id),
            recipient_email=new_email,
            subject=subject,
            html_content=html_body,
            text_content=text_body,
        )

        return IdentityRecoveryCompleteResponse(
            message="Administrator identity successfully updated. All previous sessions revoked.",
            laboratory_id=lab.id,
            previous_email=old_email,
            new_email=new_email,
            completed_at=completed_at,
        )
