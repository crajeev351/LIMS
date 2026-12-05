"""FastAPI HTTP Router for L8.7 Authorized Signatory Management.

Mounted under reports_router (/api/v1/reports and /api/v1/lab/reports).
All endpoints enforce tenant isolation and RBAC via require_permission.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import (
    APIRouter,
    Body,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import (
    get_current_tenant_id as get_tenant_id,
)
from app.common.deps import (
    get_current_user_id,
    get_db,
    get_storage,
)
from app.infrastructure.storage.service import S3StorageService
from app.modules.access_control.dependencies import require_any_permission, require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.reports.signatory_schemas import (
    AssignTemplateSignatoriesRequest,
    AuthorizedSignatoryCreateRequest,
    AuthorizedSignatoryDetailResponse,
    AuthorizedSignatoryListResponse,
    AuthorizedSignatoryRevokeRequest,
    AuthorizedSignatoryUpdateRequest,
    SignatoryMetadataOptionsResponse,
    SignatureAssetAccessResponse,
    SignatureAssetUploadResponse,
    SignatureBase64UploadRequest,
    TemplateSignatoryBindingResponse,
    ValidateSignatoryRequest,
    ValidateSignatoryResponse,
)
from app.modules.reports.signatory_service import SignatoryService

signatory_router = APIRouter(tags=["Authorized Signatories"])


@signatory_router.get(
    "/signatories/metadata/options",
    response_model=SignatoryMetadataOptionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Authorized Signatory Metadata Options",
)
async def get_signatory_metadata_options(
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_any_permission(
            (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        )
    ),
) -> SignatoryMetadataOptionsResponse:
    """Return dynamic signatory scope categories, methods, statuses, employees, and templates."""
    return await SignatoryService.get_metadata_options(db=db, tenant_id=tenant_id)


@signatory_router.post(
    "/signatories",
    response_model=AuthorizedSignatoryDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Authorized Signatory",
)
async def create_signatory(
    payload: AuthorizedSignatoryCreateRequest,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.SETTINGS.value, PermissionAction.CREATE.value)
    ),
) -> AuthorizedSignatoryDetailResponse:
    """Register a new authorized signatory for the active laboratory tenant."""
    return await SignatoryService.create_signatory(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=user_id,
        payload=payload,
    )


@signatory_router.get(
    "/signatories",
    response_model=AuthorizedSignatoryListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Authorized Signatories",
)
async def list_signatories(
    status_filter: str | None = Query(None, alias="status"),
    scope_category: str | None = Query(None),
    active_only: bool = Query(False),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_any_permission(
            (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        )
    ),
) -> AuthorizedSignatoryListResponse:
    """List tenant authorized signatories with optional status and scope filters."""
    return await SignatoryService.list_signatories(
        db=db,
        tenant_id=tenant_id,
        status_filter=status_filter,
        scope_category=scope_category,
        active_only=active_only,
    )


@signatory_router.get(
    "/signatories/{signatory_id}",
    response_model=AuthorizedSignatoryDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Authorized Signatory",
)
async def get_signatory(
    signatory_id: uuid.UUID,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_any_permission(
            (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        )
    ),
) -> AuthorizedSignatoryDetailResponse:
    """Fetch a single authorized signatory record scoped to tenant."""
    return await SignatoryService.get_signatory(
        db=db,
        tenant_id=tenant_id,
        signatory_id=signatory_id,
    )


@signatory_router.put(
    "/signatories/{signatory_id}",
    response_model=AuthorizedSignatoryDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Authorized Signatory",
)
async def update_signatory(
    signatory_id: uuid.UUID,
    payload: AuthorizedSignatoryUpdateRequest,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.SETTINGS.value, PermissionAction.EDIT.value)
    ),
) -> AuthorizedSignatoryDetailResponse:
    """Update signatory designation, qualification, scope, validity dates, or status."""
    return await SignatoryService.update_signatory(
        db=db,
        tenant_id=tenant_id,
        signatory_id=signatory_id,
        actor_user_id=user_id,
        payload=payload,
    )


@signatory_router.delete(
    "/signatories/{signatory_id}",
    response_model=AuthorizedSignatoryDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke / Deactivate Authorized Signatory",
)
async def delete_signatory(
    signatory_id: uuid.UUID,
    reason: str = Query("Signatory authorization revoked", min_length=3, max_length=1000),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.SETTINGS.value, PermissionAction.DELETE.value)
    ),
) -> AuthorizedSignatoryDetailResponse:
    """Soft-revoke an authorized signatory while preserving historical report signature links."""
    return await SignatoryService.revoke_signatory(
        db=db,
        tenant_id=tenant_id,
        signatory_id=signatory_id,
        actor_user_id=user_id,
        reason=reason,
    )


@signatory_router.post(
    "/signatories/{signatory_id}/revoke",
    response_model=AuthorizedSignatoryDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke Authorized Signatory with Audit Reason",
)
async def revoke_signatory_explicit(
    signatory_id: uuid.UUID,
    payload: AuthorizedSignatoryRevokeRequest,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.SETTINGS.value, PermissionAction.DELETE.value)
    ),
) -> AuthorizedSignatoryDetailResponse:
    """Revoke signatory authorization with explicit audit reason."""
    return await SignatoryService.revoke_signatory(
        db=db,
        tenant_id=tenant_id,
        signatory_id=signatory_id,
        actor_user_id=user_id,
        reason=payload.reason,
    )


@signatory_router.post(
    "/signatories/{signatory_id}/signature",
    response_model=SignatureAssetUploadResponse,
    status_code=status.HTTP_200_OK,
    summary="Upload Signatory Digital Signature or Official Stamp",
)
async def upload_signatory_signature(
    signatory_id: uuid.UUID,
    request: Request,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    storage: S3StorageService = Depends(get_storage),
    _perm: Any = Depends(
        require_permission(PermissionModule.SETTINGS.value, PermissionAction.EDIT.value)
    ),
) -> SignatureAssetUploadResponse:
    """Upload signature/stamp image via multipart/form-data or JSON base64 payload."""
    content_type = request.headers.get("content-type", "").lower()

    if "application/json" in content_type:
        raw_json = await request.json()
        payload = SignatureBase64UploadRequest.model_validate(raw_json)
        return await SignatoryService.upload_signature_base64(
            db=db,
            tenant_id=tenant_id,
            signatory_id=signatory_id,
            actor_user_id=user_id,
            payload=payload,
            storage=storage,
        )

    if "multipart/form-data" in content_type:
        form = await request.form()
        file_obj = form.get("file")
        if file_obj is None or not hasattr(file_obj, "read"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Multipart upload requires 'file' form field",
            )
        assert isinstance(file_obj, UploadFile) or hasattr(file_obj, "read")
        asset_type = str(form.get("asset_type") or "signature")
        raw_bytes = await file_obj.read()
        filename = getattr(file_obj, "filename", None) or f"{asset_type}.png"
        return await SignatoryService.upload_signature_asset(
            db=db,
            tenant_id=tenant_id,
            signatory_id=signatory_id,
            actor_user_id=user_id,
            raw_bytes=raw_bytes,
            filename=filename,
            asset_type=asset_type,
            storage=storage,
        )

    raise HTTPException(
        status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        detail=f"Expected multipart/form-data or application/json payload (received '{content_type}')",
    )


@signatory_router.get(
    "/signatories/{signatory_id}/signature",
    response_model=SignatureAssetAccessResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Protected Signature or Stamp Asset Access",
)
async def get_signatory_signature_asset(
    signatory_id: uuid.UUID,
    asset_type: str = Query("signature", pattern="^(signature|stamp)$"),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    storage: S3StorageService = Depends(get_storage),
    _perm: Any = Depends(
        require_any_permission(
            (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        )
    ),
) -> SignatureAssetAccessResponse:
    """Generate short-lived presigned URL or authorized inline data URI for signature/stamp preview."""
    return await SignatoryService.get_signature_asset_access(
        db=db,
        tenant_id=tenant_id,
        signatory_id=signatory_id,
        asset_type=asset_type,
        storage=storage,
    )


@signatory_router.post(
    "/signatories/{signatory_id}/validate",
    response_model=ValidateSignatoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Validate Authorized Signatory Eligibility",
)
async def validate_signatory_eligibility(
    signatory_id: uuid.UUID,
    payload: ValidateSignatoryRequest = Body(default_factory=ValidateSignatoryRequest),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_any_permission(
            (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        )
    ),
) -> ValidateSignatoryResponse:
    """Validate signatory status, date bounds, scope category/tests, and template bindings."""
    return await SignatoryService.validate_signatory(
        db=db,
        tenant_id=tenant_id,
        signatory_id=signatory_id,
        payload=payload,
    )


@signatory_router.post(
    "/templates/{template_id}/signatories",
    response_model=list[TemplateSignatoryBindingResponse],
    status_code=status.HTTP_200_OK,
    summary="Assign Authorized Signatories to Report Template",
)
async def assign_template_signatories(
    template_id: uuid.UUID,
    payload: AssignTemplateSignatoriesRequest,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.SETTINGS.value, PermissionAction.EDIT.value)
    ),
) -> list[TemplateSignatoryBindingResponse]:
    """Bind one or more authorized signatories to a report template."""
    return await SignatoryService.assign_template_signatories(
        db=db,
        tenant_id=tenant_id,
        template_id=template_id,
        actor_user_id=user_id,
        payload=payload,
    )


@signatory_router.get(
    "/templates/{template_id}/signatories",
    response_model=list[TemplateSignatoryBindingResponse],
    status_code=status.HTTP_200_OK,
    summary="List Report Template Signatories",
)
async def list_template_signatories(
    template_id: uuid.UUID,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_any_permission(
            (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        )
    ),
) -> list[TemplateSignatoryBindingResponse]:
    """List ordered authorized signatories bound to a report template."""
    return await SignatoryService.list_template_signatories(
        db=db,
        tenant_id=tenant_id,
        template_id=template_id,
    )


@signatory_router.delete(
    "/templates/{template_id}/signatories/{signatory_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove Authorized Signatory from Report Template",
)
async def remove_template_signatory(
    template_id: uuid.UUID,
    signatory_id: uuid.UUID,
    tenant_id: uuid.UUID = Depends(get_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    _perm: Any = Depends(
        require_permission(PermissionModule.SETTINGS.value, PermissionAction.DELETE.value)
    ),
) -> Response:
    """Unbind a signatory from a report template."""
    await SignatoryService.remove_template_signatory(
        db=db,
        tenant_id=tenant_id,
        template_id=template_id,
        signatory_id=signatory_id,
        actor_user_id=user_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
