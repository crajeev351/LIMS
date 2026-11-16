"""FastAPI HTTP Routers for Laboratory Equipment Calibration Governance and Expiry Enforcement."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.equipment.calibration_schemas import (
    CalibrationListResponse,
    CalibrationResponse,
    CreateCalibrationRequest,
    ExpiringInstrumentsListResponse,
    InstrumentReadinessResponse,
    OverrideCalibrationRequest,
    PresignedUploadUrlResponse,
)
from app.modules.equipment.calibration_service import CalibrationService
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

calibration_router = APIRouter(
    prefix="/lab/equipment", tags=["Laboratory Equipment Calibration Governance"]
)


@calibration_router.get(
    "/calibrations/expiring",
    response_model=ExpiringInstrumentsListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Instruments Approaching Calibration Expiry",
)
async def list_expiring_calibrations(
    within_days: int = Query(default=30, ge=1, le=365),
    include_overdue: bool = Query(default=True),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.EQUIPMENT.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> ExpiringInstrumentsListResponse:
    """Lists equipment assets whose calibration is expiring within the specified threshold window or already overdue."""
    return await CalibrationService.list_expiring_instruments(
        db=db,
        tenant_id=context.membership.tenant_id,
        laboratory_id=context.membership.laboratory_id,
        within_days=within_days,
        include_overdue=include_overdue,
        page=page,
        page_size=page_size,
    )


@calibration_router.get(
    "/{instrument_id}/readiness",
    response_model=InstrumentReadinessResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify Instrument Testing Readiness (ISO 17025)",
)
async def check_instrument_readiness(
    instrument_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.EQUIPMENT.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> InstrumentReadinessResponse:
    """Evaluates whether an instrument is operational and accredited for test scheduling."""
    return await CalibrationService.check_instrument_readiness(
        db=db,
        tenant_id=context.membership.tenant_id,
        instrument_id=instrument_id,
    )


@calibration_router.get(
    "/{instrument_id}/calibrations",
    response_model=CalibrationListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Instrument Calibration History",
)
async def list_calibrations(
    instrument_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.EQUIPMENT.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> CalibrationListResponse:
    """Lists historical calibration records for an instrument asset."""
    return await CalibrationService.list_calibrations(
        db=db,
        tenant_id=context.membership.tenant_id,
        instrument_id=instrument_id,
        page=page,
        page_size=page_size,
    )


@calibration_router.post(
    "/{instrument_id}/calibrations",
    response_model=CalibrationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record Accredited Instrument Calibration",
)
async def create_calibration(
    instrument_id: uuid.UUID,
    payload: CreateCalibrationRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.EQUIPMENT.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> CalibrationResponse:
    """Records an accredited calibration certificate and synchronizes the instrument calibration schedule."""
    return await CalibrationService.create_calibration(
        db=db,
        tenant_id=context.membership.tenant_id,
        instrument_id=instrument_id,
        payload=payload,
    )


@calibration_router.get(
    "/{instrument_id}/calibrations/{calibration_id}",
    response_model=CalibrationResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Calibration Record Details",
)
async def get_calibration(
    instrument_id: uuid.UUID,
    calibration_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.EQUIPMENT.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> CalibrationResponse:
    """Retrieves specific calibration certificate details and metadata."""
    return await CalibrationService.get_calibration(
        db=db,
        tenant_id=context.membership.tenant_id,
        instrument_id=instrument_id,
        calibration_id=calibration_id,
    )


@calibration_router.post(
    "/{instrument_id}/calibrations/{calibration_id}/override",
    response_model=CalibrationResponse,
    status_code=status.HTTP_200_OK,
    summary="Authorize Quality Head Calibration Override",
)
async def override_calibration(
    instrument_id: uuid.UUID,
    calibration_id: uuid.UUID,
    payload: OverrideCalibrationRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.EQUIPMENT.value,
            PermissionAction.APPROVE.value,
        )
    ),
) -> CalibrationResponse:
    """Records an auditable Quality Head / Technical Manager override authorizing exceptional use of an expired instrument."""
    return await CalibrationService.override_calibration(
        db=db,
        tenant_id=context.membership.tenant_id,
        instrument_id=instrument_id,
        calibration_id=calibration_id,
        user_id=context.membership.user_id,
        payload=payload,
    )


@calibration_router.post(
    "/{instrument_id}/calibrations/upload-url",
    response_model=PresignedUploadUrlResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate Presigned Certificate Upload URL",
)
async def generate_certificate_upload_url(
    instrument_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.EQUIPMENT.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> PresignedUploadUrlResponse:
    """Generates a short-lived presigned upload URL for direct certificate PDF upload to secure S3 storage."""
    return CalibrationService.generate_certificate_upload_url(
        tenant_id=context.membership.tenant_id,
        instrument_id=instrument_id,
    )
