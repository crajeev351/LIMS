"""Laboratory License Key Management and Lifecycle Service.

Implements:
- Single-use 16-digit license issuance with versioned HMAC verifier storage.
- Zero-knowledge key storage (raw keys are NEVER persisted in database).
- Resend-activation with automatic revocation of superseded unredeemed keys.
- Immutable protection: Refuses to resend or revoke already REDEEMED keys.
- Asynchronous email dispatch via Celery notifications worker.
- Audit trail recording with recursive state sanitization.
"""

import math
import uuid
from datetime import UTC, datetime

from fastapi import status as http_status
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.audit import record_audit_log
from app.common.email import normalize_email
from app.core.config import Settings, get_settings
from app.core.exceptions import APIException, ConflictError, NotFoundError, ValidationError
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.common.enums import ActorType, LicenseStatus
from app.modules.laboratories.models import Laboratory
from app.modules.licenses.crypto import (
    compute_license_key_hash,
    format_license_key,
    generate_16_digit_license_key,
    normalize_license_key,
)
from app.modules.licenses.models import LicenseKey
from app.modules.licenses.schemas import (
    IssueLicenseRequest,
    IssueLicenseResponse,
    LicenseListResponse,
    LicenseSummaryResponse,
    ResendActivationRequest,
    RevokeLicenseRequest,
)
from app.modules.notifications.email_service import get_email_service
from app.modules.notifications.tasks import send_email_task
from app.modules.platform.models import PlatformAdmin
from app.modules.subscriptions.models import Subscription


def mask_license_key(raw_key: str) -> str:
    """Masks a license key for safe operational logging (e.g. 'XXXX-XXXX-XXXX-1234')."""
    try:
        cleaned = normalize_license_key(raw_key)
        return f"XXXX-XXXX-XXXX-{cleaned[-4:]}"
    except ValueError:
        return "XXXX-XXXX-XXXX-XXXX"


class LicenseService:
    """High-level service for license key generation, issuance, lifecycle, and verification."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def is_key_hash_collision(
        self,
        session: AsyncSession,
        key_hash: str,
    ) -> bool:
        """Checks if a generated key verifier hash already exists in the database."""
        stmt = select(LicenseKey.id).where(LicenseKey.key_hash == key_hash).limit(1)
        result = await session.execute(stmt)
        return result.scalar_one_or_none() is not None

    async def generate_unique_license_key(
        self,
        session: AsyncSession,
        pepper_version: str | None = None,
        max_retries: int = 5,
    ) -> tuple[str, str]:
        """Generates an unguessable 16-digit license key with zero verifier hash collisions."""
        for _attempt in range(1, max_retries + 1):
            raw_key = generate_16_digit_license_key()
            key_hash = compute_license_key_hash(
                raw_key=raw_key,
                pepper_version=pepper_version,
                settings=self.settings,
            )

            is_duplicate = await self.is_key_hash_collision(session, key_hash)
            if not is_duplicate:
                return raw_key, key_hash

        raise RuntimeError(f"Failed to generate unique license key after {max_retries} attempts.")

    async def issue_license_for_laboratory(
        self,
        session: AsyncSession,
        laboratory_id: uuid.UUID,
        payload: IssueLicenseRequest,
        current_admin: PlatformAdmin,
        client_ip: str | None = None,
        user_agent: str | None = None,
        correlation_id: str | None = None,
    ) -> IssueLicenseResponse:
        """Issues an initial single-use activation license for a registered laboratory.

        Enforces:
        - Laboratory and active subscription existence.
        - Primary administrator email binding.
        - Uniqueness constraint: Blocks if an active (GENERATED or SENT) key already exists.
        - Zero-knowledge storage: Plaintext key is NOT stored in the database.
        - Celery email dispatch to registered contact.
        - Audit trail logging.
        """
        # 1. Fetch Laboratory with Tenant and Contacts
        lab_stmt = (
            select(Laboratory)
            .options(
                selectinload(Laboratory.tenant),
                selectinload(Laboratory.contacts),
            )
            .where(Laboratory.id == laboratory_id)
        )
        lab_res = await session.execute(lab_stmt)
        laboratory = lab_res.scalar_one_or_none()
        if not laboratory:
            raise NotFoundError(f"Laboratory with ID '{laboratory_id}' was not found.")

        # 2. Resolve Primary Administrator Contact
        primary_contact = next(
            (c for c in laboratory.contacts if c.is_primary),
            laboratory.contacts[0] if laboratory.contacts else None,
        )
        if not primary_contact:
            raise NotFoundError("Primary administrator contact not found for this laboratory.")

        # 3. Resolve Active Subscription
        sub_stmt = (
            select(Subscription)
            .where(Subscription.laboratory_id == laboratory_id)
            .order_by(Subscription.created_at.desc())
            .limit(1)
        )
        sub_res = await session.execute(sub_stmt)
        subscription = sub_res.scalar_one_or_none()
        if not subscription:
            raise NotFoundError("Subscription record not found for this laboratory.")

        # 4. Check for existing active unredeemed license
        active_stmt = (
            select(LicenseKey)
            .where(
                LicenseKey.laboratory_id == laboratory_id,
                LicenseKey.status.in_([LicenseStatus.GENERATED.value, LicenseStatus.SENT.value]),
            )
            .limit(1)
        )
        existing_active = (await session.execute(active_stmt)).scalar_one_or_none()
        if existing_active:
            raise ConflictError(
                message="An active unredeemed license key already exists for this laboratory. Use resend-activation to revoke and reissue a new key.",
                code="LICENSE_ALREADY_ISSUED",
            )

        # 5. Generate 16-digit random key and HMAC verifier
        raw_key, key_hash = await self.generate_unique_license_key(session)
        formatted_key = format_license_key(raw_key)

        expires_at = payload.custom_expires_at or subscription.activation_deadline

        # 6. Create LicenseKey record
        license_key = LicenseKey(
            laboratory_id=laboratory.id,
            tenant_id=laboratory.tenant.id,
            subscription_id=subscription.id,
            registered_email=primary_contact.email,
            normalized_email=normalize_email(primary_contact.email),
            key_hash=key_hash,
            status=LicenseStatus.GENERATED.value,
            issued_at=datetime.now(UTC),
            expires_at=expires_at,
        )
        session.add(license_key)
        await session.flush()

        email_queued = False
        # 7. Queue Activation Email via Celery
        if payload.send_email:
            email_service = get_email_service()
            deadline_str = expires_at.strftime("%d %B %Y %H:%M UTC")
            subject, html_content, text_content = email_service.render_activation_email(
                laboratory_name=laboratory.name,
                registered_email=primary_contact.email,
                formatted_key=formatted_key,
                activation_deadline=deadline_str,
            )

            email_log = await email_service.create_email_log(
                session=session,
                recipient_email=primary_contact.email,
                template_name="LAB_ACTIVATION",
                subject=subject,
                laboratory_id=laboratory.id,
                tenant_id=laboratory.tenant.id,
            )

            send_email_task.delay(
                email_log_id_str=str(email_log.id),
                recipient_email=primary_contact.email,
                subject=subject,
                html_content=html_content,
                text_content=text_content,
            )

            license_key.status = LicenseStatus.SENT.value
            email_queued = True

        # 8. Record Audit Trail (Masked key prefix only, never full key!)
        await record_audit_log(
            session=session,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=current_admin.id,
            action="LICENSE_ISSUED",
            entity_type="license_key",
            entity_id=str(license_key.id),
            tenant_id=laboratory.tenant.id,
            laboratory_id=laboratory.id,
            ip_address=client_ip,
            user_agent=user_agent,
            request_id=correlation_id,
            after_state={
                "license_id": str(license_key.id),
                "status": license_key.status,
                "registered_email": license_key.registered_email,
                "expires_at": license_key.expires_at.isoformat(),
            },
            details={
                "lab_name": laboratory.name,
                "key_prefix": raw_key[:4],
                "email_queued": email_queued,
            },
        )

        await session.commit()
        await set_super_admin_context(session, True)

        # 9. Handle One-Time Raw Key Display (if explicitly enabled)
        should_display = payload.display_raw_key and self.settings.show_raw_license_key_on_issuance

        return IssueLicenseResponse(
            license_id=license_key.id,
            laboratory_id=laboratory.id,
            tenant_id=laboratory.tenant.id,
            subscription_id=subscription.id,
            registered_email=license_key.registered_email,
            status=license_key.status,
            issued_at=license_key.issued_at,
            expires_at=license_key.expires_at,
            raw_key=raw_key if should_display else None,
            formatted_key=formatted_key if should_display else None,
            email_queued=email_queued,
            message="License activation key successfully issued and activation email queued.",
        )

    async def resend_activation_key(
        self,
        session: AsyncSession,
        laboratory_id: uuid.UUID,
        payload: ResendActivationRequest,
        current_admin: PlatformAdmin,
        client_ip: str | None = None,
        user_agent: str | None = None,
        correlation_id: str | None = None,
    ) -> IssueLicenseResponse:
        """Resends activation credentials using the Zero-Knowledge Revoke-and-Reissue Pattern (Option C).

        Security & Business Invariants:
        1. Plaintext keys are unrecoverable by mathematical design.
        2. If the current license is already REDEEMED, the request is REJECTED with HTTP 400.
        3. If unredeemed (GENERATED/SENT/EXPIRED), the previous key is atomically transitioned to REVOKED.
        4. A fresh 16-digit key is generated, HMAC-hashed, bound to the lab, and dispatched via background worker.
        """
        # 1. Fetch Laboratory with Tenant and Contacts
        lab_stmt = (
            select(Laboratory)
            .options(
                selectinload(Laboratory.tenant),
                selectinload(Laboratory.contacts),
            )
            .where(Laboratory.id == laboratory_id)
        )
        lab_res = await session.execute(lab_stmt)
        laboratory = lab_res.scalar_one_or_none()
        if not laboratory:
            raise NotFoundError(f"Laboratory with ID '{laboratory_id}' was not found.")

        primary_contact = next(
            (c for c in laboratory.contacts if c.is_primary),
            laboratory.contacts[0] if laboratory.contacts else None,
        )
        if not primary_contact:
            raise NotFoundError("Primary administrator contact not found for this laboratory.")

        # 2. Resolve Subscription
        sub_stmt = (
            select(Subscription)
            .where(Subscription.laboratory_id == laboratory_id)
            .order_by(Subscription.created_at.desc())
            .limit(1)
        )
        subscription = (await session.execute(sub_stmt)).scalar_one_or_none()
        if not subscription:
            raise NotFoundError("Subscription record not found for this laboratory.")

        # 3. Query existing licenses for this laboratory
        lic_stmt = (
            select(LicenseKey)
            .where(LicenseKey.laboratory_id == laboratory_id)
            .order_by(LicenseKey.created_at.desc())
        )
        licenses = (await session.execute(lic_stmt)).scalars().all()

        # Check for REDEEMED license invariant
        for lic in licenses:
            if lic.status == LicenseStatus.REDEEMED.value:
                raise APIException(
                    code="LICENSE_ALREADY_REDEEMED",
                    message="Cannot resend activation instructions: This laboratory license has already been activated and redeemed.",
                    status_code=http_status.HTTP_400_BAD_REQUEST,
                )

        # 4. Revoke all active or pending unredeemed licenses
        revoked_count = 0
        old_license_id = None
        for lic in licenses:
            if lic.status in (
                LicenseStatus.GENERATED.value,
                LicenseStatus.SENT.value,
                LicenseStatus.EXPIRED.value,
            ):
                lic.status = LicenseStatus.REVOKED.value
                revoked_count += 1
                if old_license_id is None:
                    old_license_id = lic.id

        await session.flush()

        # 5. Generate fresh 16-digit key and HMAC hash
        raw_key, key_hash = await self.generate_unique_license_key(session)
        formatted_key = format_license_key(raw_key)

        expires_at = subscription.activation_deadline

        # 6. Create new LicenseKey record
        new_license = LicenseKey(
            laboratory_id=laboratory.id,
            tenant_id=laboratory.tenant.id,
            subscription_id=subscription.id,
            registered_email=primary_contact.email,
            normalized_email=normalize_email(primary_contact.email),
            key_hash=key_hash,
            status=LicenseStatus.GENERATED.value,
            issued_at=datetime.now(UTC),
            expires_at=expires_at,
        )
        session.add(new_license)
        await session.flush()

        # 7. Queue Activation Email via Celery
        email_service = get_email_service()
        deadline_str = expires_at.strftime("%d %B %Y %H:%M UTC")
        subject, html_content, text_content = email_service.render_activation_email(
            laboratory_name=laboratory.name,
            registered_email=primary_contact.email,
            formatted_key=formatted_key,
            activation_deadline=deadline_str,
        )

        email_log = await email_service.create_email_log(
            session=session,
            recipient_email=primary_contact.email,
            template_name="LAB_ACTIVATION",
            subject=subject,
            laboratory_id=laboratory.id,
            tenant_id=laboratory.tenant.id,
        )

        send_email_task.delay(
            email_log_id_str=str(email_log.id),
            recipient_email=primary_contact.email,
            subject=subject,
            html_content=html_content,
            text_content=text_content,
        )

        new_license.status = LicenseStatus.SENT.value

        # 8. Record Audit Trail
        await record_audit_log(
            session=session,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=current_admin.id,
            action="LICENSE_RESENT",
            entity_type="license_key",
            entity_id=str(new_license.id),
            tenant_id=laboratory.tenant.id,
            laboratory_id=laboratory.id,
            ip_address=client_ip,
            user_agent=user_agent,
            request_id=correlation_id,
            before_state={"superseded_license_id": str(old_license_id) if old_license_id else None},
            after_state={
                "new_license_id": str(new_license.id),
                "status": new_license.status,
                "registered_email": new_license.registered_email,
            },
            details={
                "lab_name": laboratory.name,
                "reason": payload.reason or "Customer requested key resend.",
                "superseded_licenses_revoked": revoked_count,
            },
        )

        await session.commit()
        await set_super_admin_context(session, True)

        should_display = payload.display_raw_key and self.settings.show_raw_license_key_on_issuance

        return IssueLicenseResponse(
            license_id=new_license.id,
            laboratory_id=laboratory.id,
            tenant_id=laboratory.tenant.id,
            subscription_id=subscription.id,
            registered_email=new_license.registered_email,
            status=new_license.status,
            issued_at=new_license.issued_at,
            expires_at=new_license.expires_at,
            raw_key=raw_key if should_display else None,
            formatted_key=formatted_key if should_display else None,
            email_queued=True,
            message="Previous unredeemed key revoked; fresh activation key issued and email queued.",
        )

    async def revoke_license_key(
        self,
        session: AsyncSession,
        license_id: uuid.UUID,
        payload: RevokeLicenseRequest,
        current_admin: PlatformAdmin,
        client_ip: str | None = None,
        user_agent: str | None = None,
        correlation_id: str | None = None,
    ) -> LicenseSummaryResponse:
        """Manually revokes an unredeemed license key.

        Enforces:
        - Must NOT be already REDEEMED (immutable).
        - Must NOT be already REVOKED.
        - Requires explicit confirmation flag.
        - Records audit log.
        """
        if not payload.confirm:
            raise ValidationError("Explicit confirmation is required to revoke a license key.")

        license_key = await session.get(LicenseKey, license_id)
        if not license_key:
            raise NotFoundError(f"License key with ID '{license_id}' was not found.")

        if license_key.status == LicenseStatus.REDEEMED.value:
            raise APIException(
                code="CANNOT_REVOKE_REDEEMED",
                message="Cannot revoke a license that has already been redeemed and activated.",
                status_code=http_status.HTTP_400_BAD_REQUEST,
            )

        if license_key.status == LicenseStatus.REVOKED.value:
            raise ConflictError("License key has already been revoked.")

        before_status = license_key.status
        license_key.status = LicenseStatus.REVOKED.value

        await record_audit_log(
            session=session,
            actor_type=ActorType.PLATFORM_ADMIN,
            actor_id=current_admin.id,
            action="LICENSE_REVOKED",
            entity_type="license_key",
            entity_id=str(license_key.id),
            tenant_id=license_key.tenant_id,
            laboratory_id=license_key.laboratory_id,
            ip_address=client_ip,
            user_agent=user_agent,
            request_id=correlation_id,
            before_state={"status": before_status},
            after_state={"status": LicenseStatus.REVOKED.value},
            details={"reason": payload.reason},
        )

        await session.commit()
        await set_super_admin_context(session, True)

        return LicenseSummaryResponse.model_validate(license_key)

    async def list_licenses(
        self,
        session: AsyncSession,
        page: int = 1,
        page_size: int = 20,
        status: LicenseStatus | None = None,
        laboratory_id: uuid.UUID | None = None,
        search: str | None = None,
        sort_by: str = "created_at",
        sort_order: str = "desc",
    ) -> LicenseListResponse:
        """Lists issued licenses with pagination, status filters, and search (strictly zero-knowledge)."""
        conditions = []

        if status:
            conditions.append(LicenseKey.status == status.value)
        if laboratory_id:
            conditions.append(LicenseKey.laboratory_id == laboratory_id)
        if search and search.strip():
            term = f"%{search.strip().lower()}%"
            conditions.append(LicenseKey.normalized_email.ilike(term))

        base_query = select(LicenseKey)
        if conditions:
            base_query = base_query.where(and_(*conditions))

        count_query = select(func.count(LicenseKey.id))
        if conditions:
            count_query = count_query.where(and_(*conditions))
        total = (await session.execute(count_query)).scalar_one()

        sort_col_map = {
            "created_at": LicenseKey.created_at,
            "issued_at": LicenseKey.issued_at,
            "expires_at": LicenseKey.expires_at,
            "status": LicenseKey.status,
        }
        sort_col = sort_col_map.get(sort_by, LicenseKey.created_at)
        base_query = base_query.order_by(
            sort_col.desc() if sort_order == "desc" else sort_col.asc()
        )

        offset = (page - 1) * page_size
        paginated_query = base_query.offset(offset).limit(page_size)
        rows = (await session.execute(paginated_query)).scalars().all()

        items = [LicenseSummaryResponse.model_validate(r) for r in rows]
        total_pages = math.ceil(total / page_size) if total > 0 else 1

        return LicenseListResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )


_license_service: LicenseService | None = None


def get_license_service(settings: Settings | None = None) -> LicenseService:
    """Returns singleton LicenseService instance."""
    global _license_service
    if _license_service is None or settings is not None:
        _license_service = LicenseService(settings=settings)
    return _license_service
