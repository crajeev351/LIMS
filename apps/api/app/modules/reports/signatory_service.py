"""Business logic for L8.7 Authorized Signatory Management.

Handles:
- Dynamic metadata loading from apps/api/data/seeds/module8_signatory_config.json
- Tenant-isolated signatory CRUD & soft-revocation
- Signature & laboratory stamp validation (magic-byte PNG/JPEG check, SHA-256) and S3/base64 persistence
- Protected asset retrieval (short-lived presigned URLs or authorized inline data URI)
- ReportTemplate <-> AuthorizedSignatory bindings (ReportTemplateSignatory)
- Eligibility validation (status, date bounds, scope category, test IDs, template bindings)
- Immutable configuration audit logging via ConfigurationAuditService
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.infrastructure.storage.exceptions import (
    StorageError,
    StorageFileTooLargeError,
    StorageInvalidFileTypeError,
)
from app.infrastructure.storage.policy import (
    inspect_file_bytes,
    sanitize_filename,
)
from app.infrastructure.storage.service import S3StorageService
from app.modules.configuration.audit_service import ConfigurationAuditService
from app.modules.configuration.models import ReportTemplate
from app.modules.reports.models import AuthorizedSignatory, ReportTemplateSignatory
from app.modules.reports.signatory_schemas import (
    AssignTemplateSignatoriesRequest,
    AuthorizedSignatoryCreateRequest,
    AuthorizedSignatoryDetailResponse,
    AuthorizedSignatoryListResponse,
    AuthorizedSignatoryUpdateRequest,
    SignatoryEmployeeOption,
    SignatoryMetadataOptionsResponse,
    SignatoryOptionItem,
    SignatoryTemplateSummary,
    SignatureAssetAccessResponse,
    SignatureAssetUploadResponse,
    SignatureBase64UploadRequest,
    TemplateSignatoryBindingResponse,
    ValidateSignatoryRequest,
    ValidateSignatoryResponse,
)
from app.modules.users.models import (
    EmployeeProfile,
    LaboratorySection,
    User,
    UserTenantMembership,
)

logger = logging.getLogger(__name__)

_SEED_PATH = (
    Path(__file__).resolve().parent.parent.parent.parent
    / "data"
    / "seeds"
    / "module8_signatory_config.json"
)


class SignatoryService:
    """Service layer for L8.7 Authorized Signatory Management."""

    @staticmethod
    def load_seed_config() -> dict[str, Any]:
        """Loads signatory configuration metadata from module8_signatory_config.json."""
        if not _SEED_PATH.exists():
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Signatory configuration seed file not found",
            )
        with open(_SEED_PATH, encoding="utf-8") as f:
            data: dict[str, Any] = json.load(f)
            return data

    @classmethod
    def _validate_option_codes(
        cls,
        seed: dict[str, Any],
        scope_category: str | None,
        signature_method: str | None,
        signatory_status: str | None,
        extra_scope_codes: set[str] | None = None,
    ) -> None:
        if scope_category is not None:
            allowed_scopes = {item["code"] for item in seed.get("scope_categories", [])}
            if extra_scope_codes:
                allowed_scopes.update(extra_scope_codes)
            allowed_scopes.add("OTHER")
            if scope_category not in allowed_scopes:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Invalid scope_category '{scope_category}'. "
                        f"Allowed: {sorted(allowed_scopes)}"
                    ),
                )
        if signature_method is not None:
            allowed_methods = {item["code"] for item in seed.get("signature_methods", [])}
            allowed_methods.add("OTHER")
            if signature_method not in allowed_methods:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Invalid signature_method '{signature_method}'. "
                        f"Allowed: {sorted(allowed_methods)}"
                    ),
                )
        if signatory_status is not None:
            allowed_statuses = {item["code"] for item in seed.get("signatory_statuses", [])}
            if signatory_status not in allowed_statuses:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Invalid signatory status '{signatory_status}'. "
                        f"Allowed: {sorted(allowed_statuses)}"
                    ),
                )

    @staticmethod
    def _effective_status(sig: AuthorizedSignatory, as_of: date | None = None) -> tuple[str, bool]:
        """Compute current status & whether signatory can sign today."""
        check_date = as_of or date.today()
        if sig.status == "REVOKED" or sig.revoked_at is not None:
            return "REVOKED", False
        if not sig.is_active or sig.status == "INACTIVE":
            return "INACTIVE", False
        if sig.valid_until is not None and sig.valid_until < check_date:
            return "EXPIRED", False
        if sig.valid_from > check_date:
            return sig.status, False
        return "ACTIVE", True

    @staticmethod
    def _audit_snapshot(sig: AuthorizedSignatory) -> dict[str, Any]:
        """Serialize compact audit state excluding bulky raw base64 blobs."""
        return {
            "id": str(sig.id),
            "employee_id": str(sig.employee_id),
            "designation": sig.designation,
            "qualification": sig.qualification,
            "scope_category": sig.scope_category,
            "scope_test_ids": [str(tid) for tid in sig.scope_test_ids]
            if sig.scope_test_ids
            else [],
            "signature_method": sig.signature_method,
            "digital_signature_url": sig.digital_signature_url,
            "digital_signature_hash": sig.digital_signature_hash,
            "has_base64_signature": bool(sig.digital_signature_base64),
            "stamp_image_url": sig.stamp_image_url,
            "stamp_image_hash": sig.stamp_image_hash,
            "valid_from": sig.valid_from.isoformat(),
            "valid_until": sig.valid_until.isoformat() if sig.valid_until else None,
            "is_active": sig.is_active,
            "status": sig.status,
            "revoked_reason": sig.revoked_reason,
        }

    @staticmethod
    async def _get_employee_info_map(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, tuple[str, str]]:
        """Resolve (full_name, email) via UserTenantMembership + EmployeeProfile."""
        if not user_ids:
            return {}
        stmt = (
            select(User.id, User.email, EmployeeProfile.full_name)
            .join(
                UserTenantMembership,
                (UserTenantMembership.user_id == User.id)
                & (UserTenantMembership.tenant_id == tenant_id),
            )
            .outerjoin(
                EmployeeProfile,
                EmployeeProfile.membership_id == UserTenantMembership.id,
            )
            .where(User.id.in_(user_ids))
        )
        rows = (await db.execute(stmt)).all()
        result: dict[uuid.UUID, tuple[str, str]] = {}
        for uid, email, full_name in rows:
            result[uid] = (full_name or email, email)
        return result

    @staticmethod
    async def _get_template_bindings_map(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        signatory_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, list[uuid.UUID]]:
        """Map signatory_id -> ordered list of assigned template IDs."""
        if not signatory_ids:
            return {}
        stmt = (
            select(ReportTemplateSignatory.signatory_id, ReportTemplateSignatory.template_id)
            .where(
                ReportTemplateSignatory.tenant_id == tenant_id,
                ReportTemplateSignatory.signatory_id.in_(signatory_ids),
            )
            .order_by(ReportTemplateSignatory.sort_order.asc())
        )
        rows = (await db.execute(stmt)).all()
        mapping: dict[uuid.UUID, list[uuid.UUID]] = {sid: [] for sid in signatory_ids}
        for sid, tid in rows:
            mapping.setdefault(sid, []).append(tid)
        return mapping

    @classmethod
    def _to_detail_response(
        cls,
        sig: AuthorizedSignatory,
        employee_map: dict[uuid.UUID, tuple[str, str]],
        bindings_map: dict[uuid.UUID, list[uuid.UUID]],
    ) -> AuthorizedSignatoryDetailResponse:
        emp_name, emp_email = employee_map.get(sig.employee_id, (None, None))
        eff_status, is_valid = cls._effective_status(sig)
        return AuthorizedSignatoryDetailResponse(
            id=sig.id,
            tenant_id=sig.tenant_id,
            employee_id=sig.employee_id,
            employee_name=emp_name,
            employee_email=emp_email,
            designation=sig.designation,
            qualification=sig.qualification,
            scope_category=sig.scope_category,
            scope_test_ids=[uuid.UUID(str(x)) for x in sig.scope_test_ids]
            if sig.scope_test_ids
            else None,
            signature_method=sig.signature_method,
            digital_signature_url=sig.digital_signature_url,
            digital_signature_hash=sig.digital_signature_hash,
            has_signature_image=bool(sig.digital_signature_url or sig.digital_signature_base64),
            stamp_image_url=sig.stamp_image_url,
            stamp_image_hash=sig.stamp_image_hash,
            has_stamp_image=bool(sig.stamp_image_url),
            valid_from=sig.valid_from,
            valid_until=sig.valid_until,
            is_active=sig.is_active,
            status=eff_status,
            is_currently_valid=is_valid,
            approved_by_user_id=sig.approved_by_user_id,
            approved_at=sig.approved_at,
            approval_remarks=sig.approval_remarks,
            revoked_by_user_id=sig.revoked_by_user_id,
            revoked_at=sig.revoked_at,
            revoked_reason=sig.revoked_reason,
            assigned_template_ids=bindings_map.get(sig.id, []),
            created_at=sig.created_at,
            updated_at=sig.updated_at,
        )

    @classmethod
    async def get_metadata_options(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
    ) -> SignatoryMetadataOptionsResponse:
        """Return dynamic options, tenant employees, and assignable templates."""
        seed = cls.load_seed_config()

        emp_stmt = (
            select(
                User.id,
                User.email,
                EmployeeProfile.full_name,
                EmployeeProfile.designation,
                EmployeeProfile.employee_id,
            )
            .join(
                UserTenantMembership,
                (UserTenantMembership.user_id == User.id)
                & (UserTenantMembership.tenant_id == tenant_id),
            )
            .outerjoin(
                EmployeeProfile,
                EmployeeProfile.membership_id == UserTenantMembership.id,
            )
            .where(UserTenantMembership.status == "ACTIVE", User.is_active.is_(True))
            .order_by(EmployeeProfile.full_name.asc().nullslast(), User.email.asc())
        )
        emp_rows = (await db.execute(emp_stmt)).all()
        employees = [
            SignatoryEmployeeOption(
                user_id=uid,
                full_name=full_name or email,
                email=email,
                designation=designation,
                employee_code=emp_code,
            )
            for uid, email, full_name, designation, emp_code in emp_rows
        ]

        tpl_stmt = (
            select(ReportTemplate)
            .where(
                (ReportTemplate.tenant_id == tenant_id) | (ReportTemplate.tenant_id.is_(None)),
                ReportTemplate.is_active.is_(True),
            )
            .order_by(ReportTemplate.name.asc())
        )
        templates = [
            SignatoryTemplateSummary(
                template_id=t.id,
                code=t.code,
                name=t.name,
                category=t.category,
                is_active=t.is_active,
            )
            for t in (await db.execute(tpl_stmt)).scalars().all()
        ]

        scope_categories = await cls._build_dynamic_scope_categories(
            db=db, tenant_id=tenant_id, seed=seed
        )

        return SignatoryMetadataOptionsResponse(
            scope_categories=[SignatoryOptionItem.model_validate(s) for s in scope_categories],
            signature_methods=seed.get("signature_methods", []),
            signatory_statuses=seed.get("signatory_statuses", []),
            allowed_image_mimes=seed.get("allowed_image_mimes", ["image/png", "image/jpeg"]),
            max_signature_file_size_mb=int(seed.get("max_signature_file_size_mb", 2)),
            default_signatories_per_report=int(seed.get("default_signatories_per_report", 1)),
            presigned_url_expiry_seconds=int(seed.get("presigned_url_expiry_seconds", 300)),
            employees=employees,
            templates=templates,
        )

    @classmethod
    async def _build_dynamic_scope_categories(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        seed: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Merge ALL scope, active tenant LaboratorySection departments, seed scopes, and OTHER."""
        seed_scopes = [dict(item) for item in seed.get("scope_categories", [])]
        by_code: dict[str, dict[str, Any]] = {}
        ordered: list[dict[str, Any]] = []

        all_item = next((s for s in seed_scopes if s.get("code") == "ALL"), None)
        if all_item:
            ordered.append(all_item)
            by_code["ALL"] = all_item

        sec_rows = (
            (
                await db.execute(
                    select(LaboratorySection)
                    .where(
                        LaboratorySection.tenant_id == tenant_id,
                        LaboratorySection.is_active.is_(True),
                    )
                    .order_by(LaboratorySection.name.asc())
                )
            )
            .scalars()
            .all()
        )
        for sec in sec_rows:
            code = (sec.code or "").strip().upper()
            if not code or code in {"ALL", "OTHER"} or code in by_code:
                continue
            entry = {
                "code": code,
                "label": f"{sec.name} ({code})",
                "description": sec.description or f"Authorized scope for {sec.name} department.",
            }
            ordered.append(entry)
            by_code[code] = entry

        for item in seed_scopes:
            code = str(item.get("code") or "").strip().upper()
            if not code or code in {"ALL", "OTHER"} or code in by_code:
                continue
            ordered.append(item)
            by_code[code] = item

        other_item = next((s for s in seed_scopes if s.get("code") == "OTHER"), None) or {
            "code": "OTHER",
            "label": "Other / Custom Department",
            "description": "Authorized for specialized, custom, or other laboratory scopes.",
        }
        ordered.append(other_item)
        return ordered

    @classmethod
    async def _require_tenant_signatory(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        signatory_id: uuid.UUID,
    ) -> AuthorizedSignatory:
        stmt = select(AuthorizedSignatory).where(
            AuthorizedSignatory.id == signatory_id,
            AuthorizedSignatory.tenant_id == tenant_id,
        )
        sig = (await db.execute(stmt)).scalar_one_or_none()
        if sig is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Authorized signatory not found for this laboratory tenant",
            )
        return sig

    @classmethod
    async def create_signatory(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        payload: AuthorizedSignatoryCreateRequest,
    ) -> AuthorizedSignatoryDetailResponse:
        seed = cls.load_seed_config()
        dynamic_scopes = await cls._build_dynamic_scope_categories(
            db=db, tenant_id=tenant_id, seed=seed
        )
        cls._validate_option_codes(
            seed=seed,
            scope_category=payload.scope_category,
            signature_method=payload.signature_method,
            signatory_status=None,
            extra_scope_codes={item["code"] for item in dynamic_scopes},
        )
        if payload.valid_until is not None and payload.valid_until < payload.valid_from:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="valid_until cannot be earlier than valid_from",
            )

        # Verify employee belongs to this tenant
        mem_stmt = select(UserTenantMembership).where(
            UserTenantMembership.tenant_id == tenant_id,
            UserTenantMembership.user_id == payload.employee_id,
            UserTenantMembership.status == "ACTIVE",
        )
        if (await db.execute(mem_stmt)).scalar_one_or_none() is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Employee is not an active member of this laboratory tenant",
            )

        sig = AuthorizedSignatory(
            tenant_id=tenant_id,
            employee_id=payload.employee_id,
            designation=payload.designation.strip(),
            qualification=payload.qualification.strip() if payload.qualification else None,
            scope_category=payload.scope_category,
            scope_test_ids=cast(Any, [str(tid) for tid in payload.scope_test_ids])
            if payload.scope_test_ids
            else None,
            signature_method=payload.signature_method,
            digital_signature_url=payload.digital_signature_url,
            digital_signature_hash=payload.digital_signature_hash,
            digital_signature_base64=payload.digital_signature_base64,
            stamp_image_url=payload.stamp_image_url,
            stamp_image_hash=payload.stamp_image_hash,
            valid_from=payload.valid_from,
            valid_until=payload.valid_until,
            is_active=payload.is_active,
            status="ACTIVE" if payload.is_active else "INACTIVE",
            approved_by_user_id=actor_user_id,
            approved_at=datetime.now(UTC),
            approval_remarks=payload.approval_remarks,
        )
        db.add(sig)
        await db.flush()

        # Validate/normalize base64 if supplied inline during creation
        if payload.digital_signature_base64:
            await cls._apply_validated_image_payload(
                seed=seed,
                sig=sig,
                raw_bytes=cls._decode_base64_image(payload.digital_signature_base64),
                filename="signature.png",
                asset_type="signature",
                storage=None,
            )
            await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="authorized_signatory",
            entity_id=sig.id,
            action="CREATE",
            tenant_id=tenant_id,
            changed_by_user_id=actor_user_id,
            before_state=None,
            after_state=cls._audit_snapshot(sig),
            change_reason=payload.approval_remarks or "Authorized signatory registered",
        )
        await db.flush()
        return await cls.get_signatory(db=db, tenant_id=tenant_id, signatory_id=sig.id)

    @classmethod
    async def list_signatories(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        status_filter: str | None = None,
        scope_category: str | None = None,
        active_only: bool = False,
    ) -> AuthorizedSignatoryListResponse:
        stmt = select(AuthorizedSignatory).where(AuthorizedSignatory.tenant_id == tenant_id)
        if active_only:
            stmt = stmt.where(AuthorizedSignatory.is_active.is_(True))
        if scope_category:
            stmt = stmt.where(AuthorizedSignatory.scope_category == scope_category)
        stmt = stmt.order_by(AuthorizedSignatory.created_at.desc())

        rows = list((await db.execute(stmt)).scalars().all())
        sig_ids = [s.id for s in rows]
        emp_ids = list({s.employee_id for s in rows})
        emp_map = await cls._get_employee_info_map(db, tenant_id, emp_ids)
        bind_map = await cls._get_template_bindings_map(db, tenant_id, sig_ids)

        items = [cls._to_detail_response(s, emp_map, bind_map) for s in rows]
        if status_filter:
            items = [item for item in items if item.status == status_filter]
        return AuthorizedSignatoryListResponse(items=items, total=len(items))

    @classmethod
    async def get_signatory(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        signatory_id: uuid.UUID,
    ) -> AuthorizedSignatoryDetailResponse:
        sig = await cls._require_tenant_signatory(db, tenant_id, signatory_id)
        emp_map = await cls._get_employee_info_map(db, tenant_id, [sig.employee_id])
        bind_map = await cls._get_template_bindings_map(db, tenant_id, [sig.id])
        return cls._to_detail_response(sig, emp_map, bind_map)

    @classmethod
    async def update_signatory(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        signatory_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        payload: AuthorizedSignatoryUpdateRequest,
    ) -> AuthorizedSignatoryDetailResponse:
        seed = cls.load_seed_config()
        sig = await cls._require_tenant_signatory(db, tenant_id, signatory_id)

        if sig.status == "REVOKED" and payload.status != "REVOKED":
            # Allow explicit reactivation only if status="ACTIVE" is intentionally provided
            if payload.status not in {"ACTIVE", "INACTIVE", None}:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid status transition for revoked signatory",
                )

        cls._validate_option_codes(
            seed=seed,
            scope_category=payload.scope_category,
            signature_method=payload.signature_method,
            signatory_status=payload.status,
            extra_scope_codes={
                item["code"]
                for item in await cls._build_dynamic_scope_categories(
                    db=db, tenant_id=tenant_id, seed=seed
                )
            },
        )

        before_state = cls._audit_snapshot(sig)

        if payload.designation is not None:
            sig.designation = payload.designation.strip()
        if payload.qualification is not None:
            sig.qualification = payload.qualification.strip()
        if payload.scope_category is not None:
            sig.scope_category = payload.scope_category
        if payload.scope_test_ids is not None:
            sig.scope_test_ids = cast(Any, [str(tid) for tid in payload.scope_test_ids])
        if payload.signature_method is not None:
            sig.signature_method = payload.signature_method
        if payload.valid_from is not None:
            sig.valid_from = payload.valid_from
        if "valid_until" in payload.model_fields_set:
            sig.valid_until = payload.valid_until
        if sig.valid_until is not None and sig.valid_until < sig.valid_from:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="valid_until cannot be earlier than valid_from",
            )
        if payload.approval_remarks is not None:
            sig.approval_remarks = payload.approval_remarks

        if payload.status is not None:
            sig.status = payload.status
            sig.is_active = payload.status == "ACTIVE"
            if payload.status == "ACTIVE":
                sig.revoked_at = None
                sig.revoked_by_user_id = None
                sig.revoked_reason = None
        elif payload.is_active is not None:
            sig.is_active = payload.is_active
            if sig.status != "REVOKED":
                sig.status = "ACTIVE" if payload.is_active else "INACTIVE"

        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="authorized_signatory",
            entity_id=sig.id,
            action="UPDATE",
            tenant_id=tenant_id,
            changed_by_user_id=actor_user_id,
            before_state=before_state,
            after_state=cls._audit_snapshot(sig),
            change_reason=payload.change_reason or "Authorized signatory updated",
        )
        await db.flush()
        return await cls.get_signatory(db=db, tenant_id=tenant_id, signatory_id=sig.id)

    @classmethod
    async def revoke_signatory(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        signatory_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        reason: str = "Signatory authorization revoked",
    ) -> AuthorizedSignatoryDetailResponse:
        sig = await cls._require_tenant_signatory(db, tenant_id, signatory_id)
        before_state = cls._audit_snapshot(sig)

        sig.is_active = False
        sig.status = "REVOKED"
        sig.revoked_by_user_id = actor_user_id
        sig.revoked_at = datetime.now(UTC)
        sig.revoked_reason = reason.strip()

        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="authorized_signatory",
            entity_id=sig.id,
            action="REVOKE",
            tenant_id=tenant_id,
            changed_by_user_id=actor_user_id,
            before_state=before_state,
            after_state=cls._audit_snapshot(sig),
            change_reason=reason.strip(),
        )
        await db.flush()
        return await cls.get_signatory(db=db, tenant_id=tenant_id, signatory_id=sig.id)

    @staticmethod
    def _decode_base64_image(raw_input: str) -> bytes:
        payload = raw_input.strip()
        if payload.startswith("data:") and "," in payload:
            payload = payload.split(",", 1)[1]
        try:
            decoded = base64.b64decode(payload, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid base64 image payload",
            ) from exc
        if not decoded:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Decoded signature image payload is empty",
            )
        return decoded

    @classmethod
    async def _apply_validated_image_payload(
        cls,
        seed: dict[str, Any],
        sig: AuthorizedSignatory,
        raw_bytes: bytes,
        filename: str,
        asset_type: str,
        storage: S3StorageService | None,
    ) -> tuple[str | None, str, str]:
        """Validate PNG/JPEG magic bytes + size limit, store in S3/base64, return (key, sha256, mime)."""
        max_mb = int(seed.get("max_signature_file_size_mb", 2))
        max_bytes = max_mb * 1024 * 1024
        allowed_mimes = set(seed.get("allowed_image_mimes", ["image/png", "image/jpeg"]))

        if len(raw_bytes) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Signature image file is empty (0 bytes)",
            )
        if len(raw_bytes) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Signature image exceeds maximum size limit of {max_mb} MB",
            )

        inspected_mime = inspect_file_bytes(raw_bytes)
        if inspected_mime not in allowed_mimes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Unsupported or spoofed image format '{inspected_mime}'. "
                    f"Allowed image MIME types: {sorted(allowed_mimes)}"
                ),
            )

        ext = ".png" if inspected_mime == "image/png" else ".jpg"
        safe_name = sanitize_filename(filename or f"{asset_type}{ext}")
        if not safe_name.lower().endswith((".png", ".jpg", ".jpeg")):
            safe_name = f"{safe_name}{ext}"

        sha256_hash = hashlib.sha256(raw_bytes).hexdigest()
        data_uri = f"data:{inspected_mime};base64,{base64.b64encode(raw_bytes).decode('ascii')}"
        object_key: str | None = None

        if storage is not None:
            try:
                meta = await storage.upload_file(
                    data=raw_bytes,
                    tenant_id=str(sig.tenant_id),
                    category="signatures",
                    filename=safe_name,
                    content_type=inspected_mime,
                    scan_malware=False,
                )
                object_key = meta.object_key
                sha256_hash = meta.sha256
            except (StorageFileTooLargeError, StorageInvalidFileTypeError) as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=str(exc),
                ) from exc
            except StorageError as exc:
                logger.warning(
                    "Object storage unavailable for signatory '%s'; preserving base64 asset: %s",
                    sig.id,
                    exc,
                )

        if asset_type == "stamp":
            sig.stamp_image_url = object_key or (
                data_uri if len(data_uri) <= 500 else f"sha256://{sha256_hash}"
            )
            sig.stamp_image_hash = sha256_hash
            if sig.digital_signature_url or sig.digital_signature_base64:
                sig.signature_method = "STAMP_AND_SIGNATURE"
        else:
            sig.digital_signature_hash = sha256_hash
            sig.digital_signature_base64 = data_uri
            if object_key is not None:
                sig.digital_signature_url = object_key
                if sig.signature_method not in {"STAMP_AND_SIGNATURE", "DIGITAL_CERTIFICATE"}:
                    sig.signature_method = "IMAGE_UPLOAD"
            else:
                sig.digital_signature_url = None
                if sig.signature_method not in {"STAMP_AND_SIGNATURE", "DIGITAL_CERTIFICATE"}:
                    sig.signature_method = "DRAWN_BASE64"

        return object_key, sha256_hash, inspected_mime

    @classmethod
    async def upload_signature_asset(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        signatory_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        raw_bytes: bytes,
        filename: str,
        asset_type: str = "signature",
        storage: S3StorageService | None = None,
    ) -> SignatureAssetUploadResponse:
        if asset_type not in {"signature", "stamp"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="asset_type must be 'signature' or 'stamp'",
            )
        seed = cls.load_seed_config()
        sig = await cls._require_tenant_signatory(db, tenant_id, signatory_id)
        before_state = cls._audit_snapshot(sig)

        object_key, sha256_hash, inspected_mime = await cls._apply_validated_image_payload(
            seed=seed,
            sig=sig,
            raw_bytes=raw_bytes,
            filename=filename,
            asset_type=asset_type,
            storage=storage,
        )
        await db.flush()

        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="authorized_signatory",
            entity_id=sig.id,
            action=f"UPLOAD_{asset_type.upper()}",
            tenant_id=tenant_id,
            changed_by_user_id=actor_user_id,
            before_state=before_state,
            after_state=cls._audit_snapshot(sig),
            change_reason=f"Uploaded validated {asset_type} image ({inspected_mime})",
        )
        await db.flush()

        return SignatureAssetUploadResponse(
            signatory_id=sig.id,
            asset_type=asset_type,
            signature_method=sig.signature_method,
            storage_key=object_key,
            sha256_hash=sha256_hash,
            content_type=inspected_mime,
            has_signature_image=bool(sig.digital_signature_url or sig.digital_signature_base64),
            has_stamp_image=bool(sig.stamp_image_url),
        )

    @classmethod
    async def upload_signature_base64(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        signatory_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        payload: SignatureBase64UploadRequest,
        storage: S3StorageService | None = None,
    ) -> SignatureAssetUploadResponse:
        raw_bytes = cls._decode_base64_image(payload.image_base64)
        return await cls.upload_signature_asset(
            db=db,
            tenant_id=tenant_id,
            signatory_id=signatory_id,
            actor_user_id=actor_user_id,
            raw_bytes=raw_bytes,
            filename=payload.filename or f"{payload.asset_type}.png",
            asset_type=payload.asset_type,
            storage=storage,
        )

    @classmethod
    async def get_signature_asset_access(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        signatory_id: uuid.UUID,
        asset_type: str = "signature",
        storage: S3StorageService | None = None,
    ) -> SignatureAssetAccessResponse:
        """Return short-lived presigned S3 URL or authorized inline data URI."""
        if asset_type not in {"signature", "stamp"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="asset_type must be 'signature' or 'stamp'",
            )
        seed = cls.load_seed_config()
        expiry = int(seed.get("presigned_url_expiry_seconds", 300))
        sig = await cls._require_tenant_signatory(db, tenant_id, signatory_id)

        object_key = sig.stamp_image_url if asset_type == "stamp" else sig.digital_signature_url
        sha256_hash = sig.stamp_image_hash if asset_type == "stamp" else sig.digital_signature_hash
        inline_data = sig.digital_signature_base64 if asset_type == "signature" else None

        if not object_key and not inline_data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No {asset_type} asset uploaded for this signatory",
            )

        presigned_url: str | None = None
        if object_key and object_key.startswith(f"tenants/{tenant_id}/") and storage is not None:
            try:
                presigned_url = storage.generate_presigned_download_url(
                    tenant_id=str(tenant_id),
                    object_key=object_key,
                    expires_in=expiry,
                )
            except StorageError as exc:
                logger.warning("Failed to sign URL for signatory %s: %s", sig.id, exc)

        content_type = "image/png"
        if inline_data and inline_data.startswith("data:") and ";" in inline_data:
            content_type = inline_data[5 : inline_data.index(";")]
        elif object_key and object_key.lower().endswith((".jpg", ".jpeg")):
            content_type = "image/jpeg"

        return SignatureAssetAccessResponse(
            signatory_id=sig.id,
            asset_type=asset_type,
            content_type=content_type,
            sha256_hash=sha256_hash,
            presigned_url=presigned_url,
            data_uri=inline_data,
            expires_in_seconds=expiry if presigned_url else None,
        )

    @classmethod
    async def assign_template_signatories(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        template_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        payload: AssignTemplateSignatoriesRequest,
    ) -> list[TemplateSignatoryBindingResponse]:
        # Verify template exists and is accessible by this tenant
        tpl_stmt = select(ReportTemplate).where(
            ReportTemplate.id == template_id,
            (ReportTemplate.tenant_id == tenant_id) | (ReportTemplate.tenant_id.is_(None)),
        )
        template = (await db.execute(tpl_stmt)).scalar_one_or_none()
        if template is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Report template not found",
            )

        # Snapshot prior bindings
        prior_stmt = select(ReportTemplateSignatory).where(
            ReportTemplateSignatory.tenant_id == tenant_id,
            ReportTemplateSignatory.template_id == template_id,
        )
        prior_rows = list((await db.execute(prior_stmt)).scalars().all())
        before_state = [
            {
                "signatory_id": str(r.signatory_id),
                "sort_order": r.sort_order,
                "is_default": r.is_default,
                "is_required": r.is_required,
            }
            for r in prior_rows
        ]

        # Validate all candidate signatories belong to tenant & aren't revoked
        candidate_ids = [item.signatory_id for item in payload.signatories]
        if candidate_ids:
            sig_stmt = select(AuthorizedSignatory).where(
                AuthorizedSignatory.tenant_id == tenant_id,
                AuthorizedSignatory.id.in_(candidate_ids),
            )
            sigs = {s.id: s for s in (await db.execute(sig_stmt)).scalars().all()}
            missing = [str(cid) for cid in candidate_ids if cid not in sigs]
            if missing:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Signatories not found for this tenant: {missing}",
                )
            revoked = [str(s.id) for s in sigs.values() if s.status == "REVOKED"]
            if revoked:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot assign revoked signatories to a template: {revoked}",
                )

        if payload.replace_existing:
            await db.execute(
                delete(ReportTemplateSignatory).where(
                    ReportTemplateSignatory.tenant_id == tenant_id,
                    ReportTemplateSignatory.template_id == template_id,
                )
            )
            await db.flush()

        existing_map = (
            {} if payload.replace_existing else {row.signatory_id: row for row in prior_rows}
        )

        seen_ids: set[uuid.UUID] = set()
        for item in payload.signatories:
            if item.signatory_id in seen_ids:
                continue
            seen_ids.add(item.signatory_id)
            if item.signatory_id in existing_map:
                binding = existing_map[item.signatory_id]
                binding.sort_order = item.sort_order
                binding.is_default = item.is_default
                binding.is_required = item.is_required
                binding.assigned_by_user_id = actor_user_id
            else:
                binding = ReportTemplateSignatory(
                    tenant_id=tenant_id,
                    template_id=template_id,
                    signatory_id=item.signatory_id,
                    sort_order=item.sort_order,
                    is_default=item.is_default,
                    is_required=item.is_required,
                    assigned_by_user_id=actor_user_id,
                )
                db.add(binding)

        await db.flush()

        after_state = [
            {
                "signatory_id": str(item.signatory_id),
                "sort_order": item.sort_order,
                "is_default": item.is_default,
                "is_required": item.is_required,
            }
            for item in payload.signatories
        ]
        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="report_template_signatories",
            entity_id=template_id,
            action="ASSIGN_TEMPLATE_SIGNATORIES",
            tenant_id=tenant_id,
            changed_by_user_id=actor_user_id,
            before_state={"bindings": before_state},
            after_state={"bindings": after_state},
            change_reason="Updated report template authorized signatory assignments",
        )
        await db.flush()
        return await cls.list_template_signatories(
            db=db, tenant_id=tenant_id, template_id=template_id
        )

    @classmethod
    async def list_template_signatories(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        template_id: uuid.UUID,
    ) -> list[TemplateSignatoryBindingResponse]:
        stmt = (
            select(ReportTemplateSignatory)
            .where(
                ReportTemplateSignatory.tenant_id == tenant_id,
                ReportTemplateSignatory.template_id == template_id,
            )
            .order_by(ReportTemplateSignatory.sort_order.asc())
        )
        bindings = list((await db.execute(stmt)).scalars().all())
        if not bindings:
            return []

        sig_ids = [b.signatory_id for b in bindings]
        sig_stmt = select(AuthorizedSignatory).where(
            AuthorizedSignatory.tenant_id == tenant_id,
            AuthorizedSignatory.id.in_(sig_ids),
        )
        sig_map = {s.id: s for s in (await db.execute(sig_stmt)).scalars().all()}
        emp_ids = list({s.employee_id for s in sig_map.values()})
        emp_map = await cls._get_employee_info_map(db, tenant_id, emp_ids)
        bind_map = await cls._get_template_bindings_map(db, tenant_id, sig_ids)

        responses: list[TemplateSignatoryBindingResponse] = []
        for b in bindings:
            sig = sig_map.get(b.signatory_id)
            if sig is None:
                continue
            responses.append(
                TemplateSignatoryBindingResponse(
                    id=b.id,
                    template_id=b.template_id,
                    signatory_id=b.signatory_id,
                    sort_order=b.sort_order,
                    is_default=b.is_default,
                    is_required=b.is_required,
                    signatory=cls._to_detail_response(sig, emp_map, bind_map),
                )
            )
        return responses

    @classmethod
    async def remove_template_signatory(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        template_id: uuid.UUID,
        signatory_id: uuid.UUID,
        actor_user_id: uuid.UUID,
    ) -> None:
        stmt = select(ReportTemplateSignatory).where(
            ReportTemplateSignatory.tenant_id == tenant_id,
            ReportTemplateSignatory.template_id == template_id,
            ReportTemplateSignatory.signatory_id == signatory_id,
        )
        binding = (await db.execute(stmt)).scalar_one_or_none()
        if binding is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Template signatory binding not found",
            )
        before_state = {
            "template_id": str(template_id),
            "signatory_id": str(signatory_id),
            "sort_order": binding.sort_order,
            "is_default": binding.is_default,
            "is_required": binding.is_required,
        }
        await db.delete(binding)
        await db.flush()
        await ConfigurationAuditService.log_change(
            db=db,
            entity_type="report_template_signatories",
            entity_id=template_id,
            action="REMOVE_TEMPLATE_SIGNATORY",
            tenant_id=tenant_id,
            changed_by_user_id=actor_user_id,
            before_state=before_state,
            after_state=None,
            change_reason="Removed signatory assignment from report template",
        )
        await db.flush()

    @classmethod
    async def validate_signatory(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        signatory_id: uuid.UUID,
        payload: ValidateSignatoryRequest,
    ) -> ValidateSignatoryResponse:
        sig = await cls._require_tenant_signatory(db, tenant_id, signatory_id)
        check_date = payload.as_of_date or date.today()
        eff_status, _ = cls._effective_status(sig, as_of=check_date)
        reasons: list[str] = []

        if eff_status == "REVOKED":
            reasons.append(f"Signatory is REVOKED ({sig.revoked_reason or 'no reason specified'})")
        elif eff_status == "INACTIVE":
            reasons.append("Signatory authorization is inactive")
        elif eff_status == "EXPIRED":
            reasons.append(f"Signatory authorization expired on {sig.valid_until}")

        if sig.valid_from > check_date:
            reasons.append(f"Signatory authorization is not active until {sig.valid_from}")

        if (
            payload.test_category
            and sig.scope_category
            and sig.scope_category.upper() != "ALL"
            and sig.scope_category.upper() != payload.test_category.strip().upper()
        ):
            reasons.append(
                f"Signatory scope '{sig.scope_category}' does not cover category '{payload.test_category}'"
            )

        if payload.test_ids and sig.scope_test_ids:
            allowed_test_set = {str(x) for x in sig.scope_test_ids}
            uncovered = [str(tid) for tid in payload.test_ids if str(tid) not in allowed_test_set]
            if uncovered:
                reasons.append(f"Signatory scope excludes requested test IDs: {uncovered}")

        if payload.template_id is not None:
            tpl_bindings_stmt = select(ReportTemplateSignatory.signatory_id).where(
                ReportTemplateSignatory.tenant_id == tenant_id,
                ReportTemplateSignatory.template_id == payload.template_id,
            )
            bound_ids = set((await db.execute(tpl_bindings_stmt)).scalars().all())
            if bound_ids and sig.id not in bound_ids:
                reasons.append(
                    "Signatory is not assigned to the configured report template signatories"
                )

        return ValidateSignatoryResponse(
            signatory_id=sig.id,
            is_valid=len(reasons) == 0,
            effective_status=eff_status,
            reasons=reasons,
        )

    @classmethod
    async def resolve_effective_signatory(
        cls,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        template_id: uuid.UUID | None = None,
    ) -> AuthorizedSignatory | None:
        """Resolve active & currently valid signatory, preferring template-bound defaults."""
        today = date.today()
        if template_id is not None:
            bound_stmt = (
                select(AuthorizedSignatory)
                .options(selectinload(AuthorizedSignatory.employee))
                .join(
                    ReportTemplateSignatory,
                    ReportTemplateSignatory.signatory_id == AuthorizedSignatory.id,
                )
                .where(
                    ReportTemplateSignatory.tenant_id == tenant_id,
                    ReportTemplateSignatory.template_id == template_id,
                    AuthorizedSignatory.tenant_id == tenant_id,
                    AuthorizedSignatory.is_active.is_(True),
                    AuthorizedSignatory.status == "ACTIVE",
                    AuthorizedSignatory.valid_from <= today,
                    (
                        AuthorizedSignatory.valid_until.is_(None)
                        | (AuthorizedSignatory.valid_until >= today)
                    ),
                )
                .order_by(
                    ReportTemplateSignatory.is_default.desc(),
                    ReportTemplateSignatory.sort_order.asc(),
                )
            )
            bound_sig = (await db.execute(bound_stmt)).scalars().first()
            if bound_sig is not None:
                return bound_sig

        fallback_stmt = (
            select(AuthorizedSignatory)
            .options(selectinload(AuthorizedSignatory.employee))
            .where(
                AuthorizedSignatory.tenant_id == tenant_id,
                AuthorizedSignatory.is_active.is_(True),
                AuthorizedSignatory.status == "ACTIVE",
                AuthorizedSignatory.valid_from <= today,
                (
                    AuthorizedSignatory.valid_until.is_(None)
                    | (AuthorizedSignatory.valid_until >= today)
                ),
            )
            .order_by(AuthorizedSignatory.created_at.desc())
        )
        return (await db.execute(fallback_stmt)).scalars().first()
