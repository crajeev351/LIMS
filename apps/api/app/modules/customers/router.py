"""FastAPI HTTP Router for Customer Management, Master Options, and Duplicate Scoring."""

import uuid
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.customers.models import CustomerActivityLog
from app.modules.customers.schemas import (
    CustomerActivityLogResponse,
    CustomerCreateRequest,
    CustomerDocumentDownloadResponse,
    CustomerDocumentResponse,
    CustomerDuplicateCheckRequest,
    CustomerDuplicateCheckResponse,
    CustomerImportCommitRequest,
    CustomerImportCommitResponse,
    CustomerImportDryRunResponse,
    CustomerListResponse,
    CustomerMergeRequest,
    CustomerMergeResponse,
    CustomerResponse,
    CustomerUpdateRequest,
)
from app.modules.customers.service import CustomerService
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

customer_router = APIRouter(prefix="/lab/customers", tags=["Laboratory Customer Management"])


@customer_router.get(
    "/master-data",
    status_code=status.HTTP_200_OK,
    summary="Get Dynamic Master Dropdown Data",
)
async def get_master_data(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value)
    ),
) -> dict[str, list]:
    """Provides customer types, categories, and payment terms for UI selectors."""
    await set_tenant_context(db, context.tenant_id)
    return await CustomerService.get_master_data(db, context.tenant_id)


@customer_router.post(
    "/check-duplicate",
    response_model=CustomerDuplicateCheckResponse,
    status_code=status.HTTP_200_OK,
    summary="Check Duplicate Risk Score",
)
async def check_duplicate(
    payload: CustomerDuplicateCheckRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value)
    ),
) -> CustomerDuplicateCheckResponse:
    """Evaluates duplicate match score against existing customer database records."""
    await set_tenant_context(db, context.tenant_id)
    return await CustomerService.check_duplicate(db, context.tenant_id, payload)


@customer_router.get(
    "",
    response_model=CustomerListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Customer Accounts",
)
async def list_customers(
    request: Request,
    search: str | None = Query(default=None),
    status: str | None = Query(default=None),
    customer_type: str | None = Query(default=None),
    category: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value)
    ),
) -> CustomerListResponse:
    """Lists customers with filtering, full-text / blind-index searching, and pagination."""
    await set_tenant_context(db, context.tenant_id)
    eff_perms = getattr(request.state, "effective_permissions", None)
    eff_scope = getattr(request.state, "effective_scope", None)
    assigned_secs = eff_perms.assigned_section_ids if eff_perms else None
    scope_str = (
        eff_scope.value if hasattr(eff_scope, "value") else str(eff_scope) if eff_scope else None
    )
    return await CustomerService.list_customers(
        db=db,
        tenant_id=context.tenant_id,
        search=search,
        status=status,
        customer_type=customer_type,
        category=category,
        is_active=is_active,
        limit=limit,
        offset=offset,
        effective_scope=scope_str,
        assigned_section_ids=assigned_secs,
        actor_id=context.user_id,
    )


@customer_router.post(
    "",
    response_model=CustomerResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Customer Account",
)
async def create_customer(
    payload: CustomerCreateRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.CREATE.value)
    ),
) -> CustomerResponse:
    """Registers a new customer account with encryption, blind indexing, and duplicate prevention."""
    await set_tenant_context(db, context.tenant_id)
    client_ip = request.client.host if request.client else None
    try:
        return await CustomerService.create_customer(
            db=db,
            tenant_id=context.tenant_id,
            req=payload,
            actor_id=context.user_id,
            ip_address=client_ip,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@customer_router.get(
    "/export",
    summary="Export Customers Directory",
)
async def export_customers(
    format: str = Query(default="xlsx", regex="^(xlsx|csv)$"),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.EXPORT.value)
    ),
) -> Response:
    """Exports customer directory with role-based field masking and formula injection escaping."""
    await set_tenant_context(db, context.tenant_id)
    can_view_sensitive = context.has_permission(
        "customers:view_sensitive"
    ) or context.has_permission("Customers:view:all")
    content, content_type, filename = await CustomerService.export_customers(
        db=db,
        tenant_id=context.tenant_id,
        export_format=format,
        can_view_sensitive=can_view_sensitive,
    )
    return Response(
        content=content,
        media_type=content_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@customer_router.post(
    "/merge",
    response_model=CustomerMergeResponse,
    status_code=status.HTTP_200_OK,
    summary="Controlled Customer Account Merge",
)
async def merge_customers(
    payload: CustomerMergeRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.EDIT.value)
    ),
) -> CustomerMergeResponse:
    """Merges two customer profiles, deactivating source and preserving historical inward integrity."""
    await set_tenant_context(db, context.tenant_id)
    client_ip = request.client.host if request.client else None
    try:
        return await CustomerService.merge_customers(
            db=db,
            tenant_id=context.tenant_id,
            req=payload,
            actor_id=context.user_id,
            ip_address=client_ip,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@customer_router.post(
    "/import/dry-run",
    response_model=CustomerImportDryRunResponse,
    status_code=status.HTTP_200_OK,
    summary="Dry-Run Validate Customer Import File",
)
async def dry_run_import(
    file: UploadFile = File(...),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.CREATE.value)
    ),
) -> CustomerImportDryRunResponse:
    """Validates an uploaded Excel or CSV file, reporting row errors and duplicate warnings."""
    await set_tenant_context(db, context.tenant_id)
    content = await file.read()
    try:
        return await CustomerService.dry_run_import(
            db=db,
            tenant_id=context.tenant_id,
            file_bytes=content,
            filename=file.filename or "import.xlsx",
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@customer_router.post(
    "/import/commit",
    response_model=CustomerImportCommitResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Commit Customer Batch Import",
)
async def commit_import(
    payload: CustomerImportCommitRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.CREATE.value)
    ),
) -> CustomerImportCommitResponse:
    """Creates customers in batch following successful dry-run validation."""
    await set_tenant_context(db, context.tenant_id)
    client_ip = request.client.host if request.client else None
    try:
        return await CustomerService.commit_import(
            db=db,
            tenant_id=context.tenant_id,
            req=payload,
            actor_id=context.user_id,
            ip_address=client_ip,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@customer_router.get(
    "/{customer_id}",
    response_model=CustomerResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Customer Details",
)
async def get_customer(
    customer_id: uuid.UUID,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value)
    ),
) -> CustomerResponse:
    """Retrieves full customer profile including contacts and addresses."""
    await set_tenant_context(db, context.tenant_id)
    # Check if user has permission to view sensitive data unmasked
    can_view_sensitive = context.has_permission(
        "customers:view_sensitive"
    ) or context.has_permission("Customers:view:all")
    eff_perms = getattr(request.state, "effective_permissions", None)
    eff_scope = getattr(request.state, "effective_scope", None)
    assigned_secs = eff_perms.assigned_section_ids if eff_perms else None
    scope_str = (
        eff_scope.value if hasattr(eff_scope, "value") else str(eff_scope) if eff_scope else None
    )
    try:
        return await CustomerService.get_customer(
            db=db,
            tenant_id=context.tenant_id,
            customer_id=customer_id,
            can_view_sensitive=can_view_sensitive,
            effective_scope=scope_str,
            assigned_section_ids=assigned_secs,
            actor_id=context.user_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e


@customer_router.put(
    "/{customer_id}",
    response_model=CustomerResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Customer Account",
)
async def update_customer(
    customer_id: uuid.UUID,
    payload: CustomerUpdateRequest,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.EDIT.value)
    ),
) -> CustomerResponse:
    """Modifies customer attributes and re-encrypts sensitive values if changed."""
    await set_tenant_context(db, context.tenant_id)
    client_ip = request.client.host if request.client else None
    try:
        return await CustomerService.update_customer(
            db=db,
            tenant_id=context.tenant_id,
            customer_id=customer_id,
            req=payload,
            actor_id=context.user_id,
            ip_address=client_ip,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@customer_router.delete(
    "/{customer_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Deactivate Customer Account",
)
async def deactivate_customer(
    customer_id: uuid.UUID,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.DELETE.value)
    ),
) -> None:
    """Soft-deactivates customer profile (blocks new inward creations; preserves historical data)."""
    await set_tenant_context(db, context.tenant_id)
    client_ip = request.client.host if request.client else None
    try:
        await CustomerService.deactivate_customer(
            db=db,
            tenant_id=context.tenant_id,
            customer_id=customer_id,
            actor_id=context.user_id,
            ip_address=client_ip,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@customer_router.post(
    "/{customer_id}/reactivate",
    status_code=status.HTTP_200_OK,
    summary="Reactivate Customer Account",
)
async def reactivate_customer(
    customer_id: uuid.UUID,
    request: Request,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.EDIT.value)
    ),
) -> dict[str, str]:
    """Reactivates a suspended customer account."""
    await set_tenant_context(db, context.tenant_id)
    client_ip = request.client.host if request.client else None
    try:
        await CustomerService.reactivate_customer(
            db=db,
            tenant_id=context.tenant_id,
            customer_id=customer_id,
            actor_id=context.user_id,
            ip_address=client_ip,
        )
        return {"status": "SUCCESS", "message": "Customer account reactivated successfully."}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@customer_router.get(
    "/{customer_id}/activity-logs",
    response_model=list[CustomerActivityLogResponse],
    status_code=status.HTTP_200_OK,
    summary="Get Customer Activity Audit Logs",
)
async def get_activity_logs(
    customer_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value)
    ),
) -> list[CustomerActivityLogResponse]:
    """Retrieves full audit log history for a specific customer."""
    await set_tenant_context(db, context.tenant_id)
    stmt = (
        select(CustomerActivityLog)
        .where(
            CustomerActivityLog.tenant_id == context.tenant_id,
            CustomerActivityLog.customer_id == customer_id,
        )
        .order_by(CustomerActivityLog.created_at.desc())
    )
    res = await db.execute(stmt)
    logs = res.scalars().all()
    return [CustomerActivityLogResponse.model_validate(log) for log in logs]


# =========================================================================
# Customer Document Endpoints (S3 Storage)
# =========================================================================
@customer_router.post(
    "/{customer_id}/documents",
    response_model=CustomerDocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload Customer Document",
)
async def upload_document(
    customer_id: uuid.UUID,
    file: UploadFile = File(...),
    document_type: str = Form(default="OTHER"),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.EDIT.value)
    ),
) -> CustomerDocumentResponse:
    """Uploads a customer KYC or compliance document to private tenant S3 bucket."""
    await set_tenant_context(db, context.tenant_id)
    content = await file.read()
    try:
        return await CustomerService.upload_document(
            db=db,
            tenant_id=context.tenant_id,
            customer_id=customer_id,
            file_bytes=content,
            filename=file.filename or "document.pdf",
            document_type=document_type,
            actor_id=context.user_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@customer_router.get(
    "/{customer_id}/documents",
    response_model=list[CustomerDocumentResponse],
    status_code=status.HTTP_200_OK,
    summary="List Customer Documents",
)
async def list_documents(
    customer_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value)
    ),
) -> list[CustomerDocumentResponse]:
    """Lists compliance and KYC documents attached to a customer profile."""
    await set_tenant_context(db, context.tenant_id)
    return await CustomerService.list_documents(db, context.tenant_id, customer_id)


@customer_router.get(
    "/{customer_id}/documents/{document_id}/download",
    response_model=CustomerDocumentDownloadResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Customer Document Presigned Download URL",
)
async def get_document_download(
    customer_id: uuid.UUID,
    document_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value)
    ),
) -> CustomerDocumentDownloadResponse:
    """Generates a secure, short-lived presigned download URL."""
    await set_tenant_context(db, context.tenant_id)
    try:
        return await CustomerService.get_document_download(
            db=db,
            tenant_id=context.tenant_id,
            customer_id=customer_id,
            document_id=document_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e


@customer_router.delete(
    "/{customer_id}/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Customer Document",
)
async def delete_document(
    customer_id: uuid.UUID,
    document_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.CUSTOMERS.value, PermissionAction.DELETE.value)
    ),
) -> None:
    """Soft-deletes a customer document from the profile."""
    await set_tenant_context(db, context.tenant_id)
    try:
        await CustomerService.delete_document(
            db=db,
            tenant_id=context.tenant_id,
            customer_id=customer_id,
            document_id=document_id,
            actor_id=context.user_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
