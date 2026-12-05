"""FastAPI Router for Laboratory Material Inward, Sample Registration, and Metadata Lookups."""

import uuid
from datetime import datetime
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
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import (
    get_current_tenant_id,
    get_current_user_id,
    get_db,
)
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.inward.schemas import (
    DeliveryModeResponse,
    InwardAcceptanceDecisionRequest,
    InwardAcceptanceRecordResponse,
    InwardAmendmentCreateRequest,
    InwardAmendmentListResponse,
    InwardAmendmentResponse,
    InwardAmendmentReviewRequest,
    InwardBatchLabelPrintRequest,
    InwardBatchLabelPrintResponse,
    InwardDetailResponse,
    InwardDirectUpdateRequest,
    InwardEntryCreateRequest,
    InwardEntryListResponse,
    InwardEntryResponse,
    InwardRegisterResponse,
    InwardSearchResultItem,
    InwardStatusHistoryResponse,
    InwardStatusResponse,
    InwardStatusTransitionRequest,
    LabelFormatResponse,
    MaterialCategoryResponse,
    RejectionReasonResponse,
    SampleAttachmentResponse,
    SampleLabelPrintRequest,
    SampleLabelReprintRequest,
    SampleLabelResponse,
    SampleOperationalStatusResponse,
    SampleOperationalStatusTransitionRequest,
    SampleResponse,
    SampleSearchResultItem,
    SampleTokenResolutionResponse,
)
from app.modules.inward.service import InwardService

router = APIRouter(prefix="/lab/inward", tags=["Material Inward & Sample Custody"])
inward_register_router = APIRouter(prefix="/lab", tags=["Inward Register & Search"])


# =============================================================================
# Master Metadata Lookups (Rule 2 Dynamic Options)
# =============================================================================
@router.get(
    "/metadata/delivery-modes",
    response_model=list[DeliveryModeResponse],
    summary="List active delivery/transit modes",
)
async def get_delivery_modes(
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[DeliveryModeResponse]:
    """Retrieves tenant-accessible delivery and shipment transit modes."""
    return await InwardService.list_delivery_modes(db, tenant_id)


@router.get(
    "/metadata/material-categories",
    response_model=list[MaterialCategoryResponse],
    summary="List active material & specimen categories",
)
async def get_material_categories(
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[MaterialCategoryResponse]:
    """Retrieves tenant-accessible material and specimen categories."""
    return await InwardService.list_material_categories(db, tenant_id)


@router.get(
    "/metadata/inward-statuses",
    response_model=list[InwardStatusResponse],
    summary="List configured inward consignment lifecycle states",
)
async def get_inward_statuses(
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[InwardStatusResponse]:
    """Retrieves configured inward consignment statuses."""
    return await InwardService.list_inward_statuses(db, tenant_id)


@router.get(
    "/metadata/operational-statuses",
    response_model=list[SampleOperationalStatusResponse],
    summary="List decoupled physical sample operational states",
)
async def get_operational_statuses(
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[SampleOperationalStatusResponse]:
    """Retrieves decoupled physical sample custody and testing operational states."""
    return await InwardService.list_operational_statuses(db, tenant_id)


@router.get(
    "/metadata/rejection-reasons",
    response_model=list[RejectionReasonResponse],
    summary="List active specimen rejection criteria",
)
async def get_rejection_reasons(
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[RejectionReasonResponse]:
    """Retrieves tenant-accessible rejection reasons and quality criteria."""
    return await InwardService.list_rejection_reasons(db, tenant_id)


@router.get(
    "/metadata/label-formats",
    response_model=list[LabelFormatResponse],
    summary="List active specimen label formats",
)
async def get_label_formats(
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[LabelFormatResponse]:
    """Retrieves supported label printing dimensions and templates (e.g. THERMAL_50X25)."""
    return await InwardService.list_label_formats(db, tenant_id)


# =============================================================================
# Specimen Token Resolution & Physical Label Printing
# =============================================================================
@router.get(
    "/samples/by-token/{qr_token}",
    response_model=SampleTokenResolutionResponse,
    summary="Resolve specimen details by scanned opaque QR token",
)
async def resolve_sample_by_token(
    qr_token: str,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> SampleTokenResolutionResponse:
    """Authorized server-side resolution of physical specimen QR codes.

    Enforces strict tenant isolation; external or unauthenticated scans fail.
    """
    try:
        return await InwardService.resolve_sample_by_token(db, tenant_id, qr_token)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        ) from e


@router.post(
    "/samples/{sample_id}/labels",
    response_model=SampleLabelResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate printable specimen barcode & QR label",
)
async def print_sample_label(
    sample_id: uuid.UUID,
    req: SampleLabelPrintRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
) -> SampleLabelResponse:
    """Generates print-ready HTML/SVG label and records print audit trail."""
    try:
        return await InwardService.print_sample_label(
            db=db,
            tenant_id=tenant_id,
            sample_id=sample_id,
            label_format=req.label_format,
            print_quantity=req.print_quantity,
            actor_id=actor_id,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e


@router.post(
    "/samples/{sample_id}/labels/reprint",
    response_model=SampleLabelResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Reprint specimen label with mandatory reason",
)
async def reprint_sample_label(
    sample_id: uuid.UUID,
    req: SampleLabelReprintRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
) -> SampleLabelResponse:
    """Controlled reprint requiring audit justification (e.g. damaged barcode, torn sticker)."""
    try:
        return await InwardService.reprint_sample_label(
            db=db,
            tenant_id=tenant_id,
            sample_id=sample_id,
            label_format=req.label_format,
            reprint_reason=req.reprint_reason,
            print_quantity=req.print_quantity,
            actor_id=actor_id,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e


@router.get(
    "/samples/{sample_id}/labels/history",
    response_model=list[SampleLabelResponse],
    summary="List print and reprint audit trail for specimen",
)
async def get_sample_labels_history(
    sample_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[SampleLabelResponse]:
    """Retrieves full audit trail of label print and reprint occurrences."""
    try:
        return await InwardService.list_sample_labels_history(db, tenant_id, sample_id)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        ) from e


# =============================================================================
# Inward Register & Search Endpoints (Part 5.8)
# =============================================================================
@router.get(
    "/register",
    response_model=InwardRegisterResponse,
    summary="Centralized Laboratory Inward Register",
)
async def get_inward_register(
    status: str | None = Query(
        default=None, description="Comma-separated status list or single status"
    ),
    customer_id: uuid.UUID | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    delivery_mode: str | None = Query(default=None),
    received_by_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> InwardRegisterResponse:
    """Centralized inward register with multi-criteria filtering and summary aggregations."""
    return await InwardService.get_inward_register(
        db=db,
        tenant_id=tenant_id,
        status=status,
        customer_id=customer_id,
        date_from=date_from,
        date_to=date_to,
        delivery_mode=delivery_mode,
        received_by_id=received_by_id,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/register/export",
    summary="Export Inward Register (CSV with formula injection protection)",
)
async def export_inward_register(
    status: str | None = Query(default=None),
    customer_id: uuid.UUID | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    delivery_mode: str | None = Query(default=None),
    received_by_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None),
    export_format: str = Query(default="csv"),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> Response:
    """Exports inward register with CSV formula injection sanitization and sensitive masking."""
    content, media_type, filename = await InwardService.export_inward_register(
        db=db,
        tenant_id=tenant_id,
        status=status,
        customer_id=customer_id,
        date_from=date_from,
        date_to=date_to,
        delivery_mode=delivery_mode,
        received_by_id=received_by_id,
        search=search,
        export_format=export_format,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/search",
    response_model=list[InwardSearchResultItem],
    summary="Fast universal search across inward consignments",
)
async def search_inward(
    request: Request,
    q: str = Query(
        ..., min_length=1, description="Search keyword, barcode, tracking no, or mobile"
    ),
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
    _perm: Any = Depends(
        require_permission(PermissionModule.MATERIAL_INWARD.value, PermissionAction.VIEW.value)
    ),
) -> list[InwardSearchResultItem]:
    """Rapid cross-attribute search matching inward numbers, tracking, customer, or blind index mobile."""
    eff_perms = getattr(request.state, "effective_permissions", None)
    eff_scope = getattr(request.state, "effective_scope", None)
    assigned_secs = eff_perms.assigned_section_ids if eff_perms else None
    scope_str = (
        eff_scope.value if hasattr(eff_scope, "value") else str(eff_scope) if eff_scope else None
    )
    return await InwardService.search_inward(
        db=db,
        tenant_id=tenant_id,
        query_str=q,
        limit=limit,
        effective_scope=scope_str,
        assigned_section_ids=assigned_secs,
        actor_id=actor_id,
    )


@router.get(
    "/samples/search",
    response_model=list[SampleSearchResultItem],
    summary="Universal physical specimen search by barcode, name, grade, or test",
)
async def search_samples(
    request: Request,
    q: str = Query(
        ..., min_length=1, description="Sample ID, barcode value, name, or requested test"
    ),
    operational_status: str | None = Query(default=None),
    inward_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
    _perm: Any = Depends(
        require_permission(PermissionModule.MATERIAL_INWARD.value, PermissionAction.VIEW.value)
    ),
) -> list[SampleSearchResultItem]:
    """Physical specimen lookup matching barcodes, tokens, batch numbers, or requested tests."""
    eff_perms = getattr(request.state, "effective_permissions", None)
    eff_scope = getattr(request.state, "effective_scope", None)
    assigned_secs = eff_perms.assigned_section_ids if eff_perms else None
    scope_str = (
        eff_scope.value if hasattr(eff_scope, "value") else str(eff_scope) if eff_scope else None
    )
    return await InwardService.search_samples(
        db=db,
        tenant_id=tenant_id,
        query_str=q,
        operational_status=operational_status,
        inward_id=inward_id,
        limit=limit,
        effective_scope=scope_str,
        assigned_section_ids=assigned_secs,
        actor_id=actor_id,
    )


# =============================================================================
# Inward Consignment Core Endpoints
# =============================================================================
@router.post(
    "",
    response_model=InwardEntryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register new multi-line material inward consignment",
)
async def create_inward_entry(
    req: InwardEntryCreateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
) -> InwardEntryResponse:
    """Creates a 4-tier material inward consignment:

    1. Inward Entry (consignment metadata, receipt verification)
    2. Inward Items (material lines, batch numbers)
    3. Physical Samples (atomic numbering e.g. INW-2026-0001-01, QR tokens)
    4. Requested Tests (bound to laboratory enabled test catalogue)
    """
    ip_address = request.client.host if request.client else None
    eff_perms = getattr(request.state, "effective_permissions", None)
    can_override_credit = (
        eff_perms.has_permission(PermissionModule.BILLING.value, PermissionAction.APPROVE.value)
        if eff_perms is not None
        else None
    )
    try:
        return await InwardService.create_inward_entry(
            db=db,
            tenant_id=tenant_id,
            req=req,
            actor_id=actor_id,
            ip_address=ip_address,
            can_override_credit=can_override_credit,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e


@router.get(
    "",
    response_model=InwardEntryListResponse,
    summary="List inward consignments with search & status filters",
)
async def list_inward_entries(
    request: Request,
    status_filter: str | None = Query(default=None, alias="status"),
    customer_id: uuid.UUID | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
    _perm: Any = Depends(
        require_permission(PermissionModule.MATERIAL_INWARD.value, PermissionAction.VIEW.value)
    ),
) -> InwardEntryListResponse:
    """Lists inward register records with customer details and pagination."""
    eff_perms = getattr(request.state, "effective_permissions", None)
    eff_scope = getattr(request.state, "effective_scope", None)
    assigned_secs = eff_perms.assigned_section_ids if eff_perms else None
    scope_str = (
        eff_scope.value if hasattr(eff_scope, "value") else str(eff_scope) if eff_scope else None
    )
    return await InwardService.list_inward_entries(
        db=db,
        tenant_id=tenant_id,
        status=status_filter,
        customer_id=customer_id,
        date_from=date_from,
        date_to=date_to,
        search=search,
        page=page,
        page_size=page_size,
        effective_scope=scope_str,
        assigned_section_ids=assigned_secs,
        actor_id=actor_id,
    )


@router.get(
    "/{inward_id}",
    response_model=InwardEntryResponse,
    summary="Get inward consignment by ID with complete 4-tier hierarchy",
)
async def get_inward_entry(
    inward_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
    _perm: Any = Depends(
        require_permission(PermissionModule.MATERIAL_INWARD.value, PermissionAction.VIEW.value)
    ),
) -> InwardEntryResponse:
    """Retrieves full inward consignment record with all items, samples, and requested tests."""
    eff_perms = getattr(request.state, "effective_permissions", None)
    eff_scope = getattr(request.state, "effective_scope", None)
    assigned_secs = eff_perms.assigned_section_ids if eff_perms else None
    scope_str = (
        eff_scope.value if hasattr(eff_scope, "value") else str(eff_scope) if eff_scope else None
    )
    try:
        return await InwardService.get_inward_entry(
            db,
            tenant_id,
            inward_id,
            effective_scope=scope_str,
            assigned_section_ids=assigned_secs,
            actor_id=actor_id,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        ) from e


@router.put(
    "/{inward_id}",
    response_model=InwardEntryResponse,
    summary="Direct update inward consignment metadata (blocked if downstream locked)",
)
async def update_inward_entry(
    inward_id: uuid.UUID,
    req: InwardDirectUpdateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
    _perm: Any = Depends(
        require_permission(PermissionModule.MATERIAL_INWARD.value, PermissionAction.EDIT.value)
    ),
) -> InwardEntryResponse:
    """Updates consignment receiving attributes. Raises 409 Conflict if locked downstream."""
    eff_perms = getattr(request.state, "effective_permissions", None)
    eff_scope = getattr(request.state, "effective_scope", None)
    assigned_secs = eff_perms.assigned_section_ids if eff_perms else None
    scope_str = (
        eff_scope.value if hasattr(eff_scope, "value") else str(eff_scope) if eff_scope else None
    )
    try:
        return await InwardService.update_inward_entry(
            db=db,
            tenant_id=tenant_id,
            inward_id=inward_id,
            req=req,
            actor_id=actor_id,
            effective_scope=scope_str,
            assigned_section_ids=assigned_secs,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e


@router.delete(
    "/{inward_id}",
    summary="Delete an accidental or unexecuted inward consignment (blocked if locked downstream)",
)
async def delete_inward_entry(
    inward_id: uuid.UUID,
    request: Request,
    reason: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
    _perm: Any = Depends(
        require_permission(PermissionModule.MATERIAL_INWARD.value, PermissionAction.DELETE.value)
    ),
) -> dict[str, object]:
    """Soft-deletes an accidental inward entry if no testing or invoicing exists."""
    eff_perms = getattr(request.state, "effective_permissions", None)
    eff_scope = getattr(request.state, "effective_scope", None)
    assigned_secs = eff_perms.assigned_section_ids if eff_perms else None
    scope_str = (
        eff_scope.value if hasattr(eff_scope, "value") else str(eff_scope) if eff_scope else None
    )
    try:
        return await InwardService.delete_inward_entry(
            db=db,
            tenant_id=tenant_id,
            inward_id=inward_id,
            actor_id=actor_id,
            reason=reason,
            effective_scope=scope_str,
            assigned_section_ids=assigned_secs,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        ) from e


@router.post(
    "/{inward_id}/downstream-lock",
    response_model=InwardEntryResponse,
    summary="Lock or unlock consignment against direct edits (downstream use gate)",
)
async def set_inward_downstream_lock(
    inward_id: uuid.UUID,
    is_locked: bool = Query(default=True),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
    _perm: Any = Depends(
        require_permission(PermissionModule.MATERIAL_INWARD.value, PermissionAction.EDIT.value)
    ),
) -> InwardEntryResponse:
    """Enforces downstream-use freeze gate once testing/invoicing has commenced."""
    return await InwardService.set_downstream_lock(
        db=db,
        tenant_id=tenant_id,
        inward_id=inward_id,
        is_locked=is_locked,
        actor_id=actor_id,
    )


# =============================================================================
# Part 5.10: Controlled Inward Amendments
# =============================================================================


@router.post(
    "/{inward_id}/amendments",
    response_model=InwardAmendmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a controlled amendment request for a locked consignment",
)
async def request_amendment(
    inward_id: uuid.UUID,
    req: InwardAmendmentCreateRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
    _perm: Any = Depends(
        require_permission(PermissionModule.MATERIAL_INWARD.value, PermissionAction.EDIT.value)
    ),
) -> InwardAmendmentResponse:
    """Creates a new sequential controlled amendment record with status PENDING."""
    return await InwardService.request_amendment(
        db=db,
        tenant_id=tenant_id,
        inward_id=inward_id,
        req=req,
        actor_id=actor_id,
    )


@router.get(
    "/{inward_id}/amendments",
    response_model=InwardAmendmentListResponse,
    summary="List all controlled amendment records for an inward consignment",
)
async def list_amendments(
    inward_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
    _perm: Any = Depends(
        require_permission(PermissionModule.MATERIAL_INWARD.value, PermissionAction.VIEW.value)
    ),
) -> InwardAmendmentListResponse:
    """Returns chronological audit trail of all controlled amendments."""
    return await InwardService.list_amendments(
        db=db,
        tenant_id=tenant_id,
        inward_id=inward_id,
    )


@router.get(
    "/{inward_id}/amendments/{amendment_id}",
    response_model=InwardAmendmentResponse,
    summary="Get single controlled amendment record detail",
)
async def get_amendment(
    inward_id: uuid.UUID,
    amendment_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
    _perm: Any = Depends(
        require_permission(PermissionModule.MATERIAL_INWARD.value, PermissionAction.VIEW.value)
    ),
) -> InwardAmendmentResponse:
    """Returns single controlled amendment record."""
    return await InwardService.get_amendment(
        db=db,
        tenant_id=tenant_id,
        inward_id=inward_id,
        amendment_id=amendment_id,
    )


@router.post(
    "/{inward_id}/amendments/{amendment_id}/review",
    response_model=InwardAmendmentResponse,
    summary="Review and approve/reject controlled amendment (Quality Sign-Off)",
)
async def review_amendment(
    inward_id: uuid.UUID,
    amendment_id: uuid.UUID,
    req: InwardAmendmentReviewRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
    _perm: Any = Depends(
        require_permission(PermissionModule.MATERIAL_INWARD.value, PermissionAction.APPROVE.value)
    ),
) -> InwardAmendmentResponse:
    """Quality Head approval/rejection of amendment with segregation of duties."""
    return await InwardService.review_amendment(
        db=db,
        tenant_id=tenant_id,
        inward_id=inward_id,
        amendment_id=amendment_id,
        req=req,
        actor_id=actor_id,
    )


@router.get(
    "/{inward_id}/detail",
    response_model=InwardDetailResponse,
    summary="Comprehensive 10-dimension Inward Detail View",
)
async def get_inward_detail(
    inward_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
    _perm: Any = Depends(
        require_permission(PermissionModule.MATERIAL_INWARD.value, PermissionAction.VIEW.value)
    ),
) -> InwardDetailResponse:
    """Retrieves full 10-dimension inward detail record aggregating customer, receiving, items, samples, tests, acceptance, attachments, labels, and audit history."""
    eff_perms = getattr(request.state, "effective_permissions", None)
    eff_scope = getattr(request.state, "effective_scope", None)
    assigned_secs = eff_perms.assigned_section_ids if eff_perms else None
    scope_str = (
        eff_scope.value if hasattr(eff_scope, "value") else str(eff_scope) if eff_scope else None
    )
    try:
        return await InwardService.get_inward_detail(
            db,
            tenant_id,
            inward_id,
            effective_scope=scope_str,
            assigned_section_ids=assigned_secs,
            actor_id=actor_id,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        ) from e


# =============================================================================
# Lifecycle State Transitions & Audit History
# =============================================================================
@router.patch(
    "/{inward_id}/status",
    response_model=InwardEntryResponse,
    summary="Transition inward consignment lifecycle state",
)
async def transition_inward_status(
    inward_id: uuid.UUID,
    req: InwardStatusTransitionRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
) -> InwardEntryResponse:
    """Transitions consignment status, validates state machine rules, and logs audit history."""
    try:
        return await InwardService.transition_inward_status(
            db=db,
            tenant_id=tenant_id,
            inward_id=inward_id,
            new_status=req.new_status,
            reason=req.reason,
            actor_id=actor_id,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e


@router.get(
    "/{inward_id}/history",
    response_model=list[InwardStatusHistoryResponse],
    summary="Get inward consignment state transition audit history",
)
async def get_inward_history(
    inward_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[InwardStatusHistoryResponse]:
    """Retrieves immutable append-only lifecycle state audit trail for an inward consignment."""
    return await InwardService.get_inward_status_history(
        db=db,
        tenant_id=tenant_id,
        inward_id=inward_id,
    )


@router.patch(
    "/samples/{sample_id}/operational-status",
    response_model=SampleResponse,
    summary="Transition physical sample operational/custody state",
)
async def transition_sample_operational_status(
    sample_id: uuid.UUID,
    req: SampleOperationalStatusTransitionRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
) -> SampleResponse:
    """Transitions physical sample operational status (e.g. AVAILABLE_FOR_TESTING -> IN_TESTING)."""
    try:
        return await InwardService.transition_sample_operational_status(
            db=db,
            tenant_id=tenant_id,
            sample_id=sample_id,
            new_status=req.new_status,
            reason=req.reason,
            actor_id=actor_id,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e


# =============================================================================
# Quality Review Acceptance Protocols & Attachments
# =============================================================================
@router.post(
    "/{inward_id}/acceptance",
    response_model=InwardAcceptanceRecordResponse,
    status_code=status.HTTP_200_OK,
    summary="Record formal quality review acceptance/rejection decision",
)
async def record_acceptance_decision(
    inward_id: uuid.UUID,
    req: InwardAcceptanceDecisionRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
    _perm: Any = Depends(
        require_permission(PermissionModule.MATERIAL_INWARD.value, PermissionAction.APPROVE.value)
    ),
) -> InwardAcceptanceRecordResponse:
    """Executes formal quality review: ACCEPTED, PARTIALLY_ACCEPTED, or REJECTED.

    Updates specimen container acceptance flags, attaches rejection reasons, and transitions consignment state.
    """
    eff_perms = getattr(request.state, "effective_permissions", None)
    eff_scope = getattr(request.state, "effective_scope", None)
    assigned_secs = eff_perms.assigned_section_ids if eff_perms else None
    scope_str = (
        eff_scope.value if hasattr(eff_scope, "value") else str(eff_scope) if eff_scope else None
    )
    can_override_credit = (
        eff_perms.has_permission(PermissionModule.BILLING.value, PermissionAction.APPROVE.value)
        if eff_perms is not None
        else None
    )
    try:
        return await InwardService.record_acceptance_decision(
            db=db,
            tenant_id=tenant_id,
            inward_id=inward_id,
            req=req,
            actor_id=actor_id,
            effective_scope=scope_str,
            assigned_section_ids=assigned_secs,
            can_override_credit=can_override_credit,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e


@router.post(
    "/{inward_id}/attachments",
    response_model=SampleAttachmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload photographic proof or delivery attachment",
)
async def upload_inward_attachment(
    inward_id: uuid.UUID,
    file: UploadFile = File(...),
    attachment_category: str = Form(default="SAMPLE_PHOTO_RECEIPT"),
    sample_id: uuid.UUID | None = Form(default=None),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
) -> SampleAttachmentResponse:
    """Uploads photo evidence (e.g. damaged container, broken seal, gate pass) to S3."""
    file_bytes = await file.read()
    try:
        return await InwardService.upload_attachment(
            db=db,
            tenant_id=tenant_id,
            inward_id=inward_id,
            file_bytes=file_bytes,
            filename=file.filename or "attachment.jpg",
            attachment_category=attachment_category,
            sample_id=sample_id,
            actor_id=actor_id,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e


@router.get(
    "/{inward_id}/attachments",
    response_model=list[SampleAttachmentResponse],
    summary="List photographic evidence and documentation attachments",
)
async def list_inward_attachments(
    inward_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[SampleAttachmentResponse]:
    """Retrieves all photos and documents attached to an inward consignment."""
    return await InwardService.list_attachments(db, tenant_id, inward_id)


@router.post(
    "/{inward_id}/labels/batch",
    response_model=InwardBatchLabelPrintResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Batch generate specimen barcode & QR labels for consignment",
)
async def batch_print_inward_labels(
    inward_id: uuid.UUID,
    req: InwardBatchLabelPrintRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
) -> InwardBatchLabelPrintResponse:
    """Batch prints labels for all or specified specimens in an inward consignment."""
    try:
        return await InwardService.batch_print_inward_labels(
            db=db,
            tenant_id=tenant_id,
            inward_id=inward_id,
            label_format=req.label_format,
            sample_ids=req.sample_ids,
            actor_id=actor_id,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e


# =============================================================================
# Register & Search Root Endpoints (Literal Spec Paths from PDF Section 13)
# =============================================================================
@inward_register_router.get(
    "/inward-register",
    response_model=InwardRegisterResponse,
    summary="Centralized Laboratory Inward Register (Spec Path)",
)
async def spec_get_inward_register(
    request: Request,
    status: str | None = Query(
        default=None, description="Comma-separated status list or single status"
    ),
    customer_id: uuid.UUID | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    delivery_mode: str | None = Query(default=None),
    received_by_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
    _perm: Any = Depends(
        require_permission(PermissionModule.MATERIAL_INWARD.value, PermissionAction.VIEW.value)
    ),
) -> InwardRegisterResponse:
    """Centralized inward register with multi-criteria filtering and summary aggregations."""
    eff_perms = getattr(request.state, "effective_permissions", None)
    eff_scope = getattr(request.state, "effective_scope", None)
    assigned_secs = eff_perms.assigned_section_ids if eff_perms else None
    scope_str = (
        eff_scope.value if hasattr(eff_scope, "value") else str(eff_scope) if eff_scope else None
    )
    return await InwardService.get_inward_register(
        db=db,
        tenant_id=tenant_id,
        status=status,
        customer_id=customer_id,
        date_from=date_from,
        date_to=date_to,
        delivery_mode=delivery_mode,
        received_by_id=received_by_id,
        search=search,
        page=page,
        page_size=page_size,
        effective_scope=scope_str,
        assigned_section_ids=assigned_secs,
        actor_id=actor_id,
    )


@inward_register_router.get(
    "/inward-register/export",
    summary="Export Inward Register (Spec Path)",
)
async def spec_export_inward_register(
    request: Request,
    status: str | None = Query(default=None),
    customer_id: uuid.UUID | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    delivery_mode: str | None = Query(default=None),
    received_by_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None),
    export_format: str = Query(default="csv"),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    actor_id: uuid.UUID = Depends(get_current_user_id),
    _perm: Any = Depends(
        require_permission(PermissionModule.MATERIAL_INWARD.value, PermissionAction.EXPORT.value)
    ),
) -> Response:
    """Exports inward register with CSV formula injection sanitization and sensitive masking."""
    eff_perms = getattr(request.state, "effective_permissions", None)
    eff_scope = getattr(request.state, "effective_scope", None)
    assigned_secs = eff_perms.assigned_section_ids if eff_perms else None
    scope_str = (
        eff_scope.value if hasattr(eff_scope, "value") else str(eff_scope) if eff_scope else None
    )
    content, media_type, filename = await InwardService.export_inward_register(
        db=db,
        tenant_id=tenant_id,
        status=status,
        customer_id=customer_id,
        date_from=date_from,
        date_to=date_to,
        delivery_mode=delivery_mode,
        received_by_id=received_by_id,
        search=search,
        export_format=export_format,
        effective_scope=scope_str,
        assigned_section_ids=assigned_secs,
        actor_id=actor_id,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@inward_register_router.get(
    "/inward-search",
    response_model=list[InwardSearchResultItem],
    summary="Fast universal search across inward consignments (Spec Path)",
)
async def spec_search_inward(
    q: str = Query(
        ..., min_length=1, description="Search keyword, barcode, tracking no, or mobile"
    ),
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[InwardSearchResultItem]:
    """Rapid cross-attribute search matching inward numbers, tracking, customer, or blind index mobile."""
    return await InwardService.search_inward(
        db=db,
        tenant_id=tenant_id,
        query_str=q,
        limit=limit,
    )


@inward_register_router.get(
    "/sample-search",
    response_model=list[SampleSearchResultItem],
    summary="Universal physical specimen search by barcode, name, grade, or test (Spec Path)",
)
async def spec_search_samples(
    q: str = Query(
        ..., min_length=1, description="Sample ID, barcode value, name, or requested test"
    ),
    operational_status: str | None = Query(default=None),
    inward_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[SampleSearchResultItem]:
    """Physical specimen lookup matching barcodes, tokens, batch numbers, or requested tests."""
    return await InwardService.search_samples(
        db=db,
        tenant_id=tenant_id,
        query_str=q,
        operational_status=operational_status,
        inward_id=inward_id,
        limit=limit,
    )
