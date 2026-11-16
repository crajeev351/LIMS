"""FastAPI HTTP Routers for Laboratory Equipment Register and Maintenance Logs."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.equipment.schemas import (
    CreateInstrumentRequest,
    CreateMaintenanceLogRequest,
    InstrumentListResponse,
    InstrumentResponse,
    InstrumentStatusTransitionRequest,
    MaintenanceLogListResponse,
    MaintenanceLogResponse,
    UpdateInstrumentRequest,
)
from app.modules.equipment.service import EquipmentService
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

equipment_router = APIRouter(prefix="/lab/equipment", tags=["Laboratory Equipment Register"])


@equipment_router.get(
    "",
    response_model=InstrumentListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Laboratory Instruments",
)
async def list_instruments(
    section_id: uuid.UUID | None = Query(default=None),
    status: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    search: str | None = Query(default=None),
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
) -> InstrumentListResponse:
    """Lists laboratory instruments with filtering and pagination."""
    return await EquipmentService.list_instruments(
        db=db,
        tenant_id=context.membership.tenant_id,
        laboratory_id=context.membership.laboratory_id,
        section_id=section_id,
        status=status,
        is_active=is_active,
        search=search,
        page=page,
        page_size=page_size,
    )


@equipment_router.post(
    "",
    response_model=InstrumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register Equipment Asset",
)
async def create_instrument(
    payload: CreateInstrumentRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.EQUIPMENT.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> InstrumentResponse:
    """Registers a new instrument or apparatus asset within the laboratory."""
    return await EquipmentService.create_instrument(
        db=db,
        tenant_id=context.membership.tenant_id,
        laboratory_id=context.membership.laboratory_id,
        payload=payload,
    )


@equipment_router.get(
    "/{instrument_id}",
    response_model=InstrumentResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Instrument Details",
)
async def get_instrument(
    instrument_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.EQUIPMENT.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> InstrumentResponse:
    """Retrieves detailed specifications for a specific instrument asset."""
    return await EquipmentService.get_instrument(
        db=db,
        tenant_id=context.membership.tenant_id,
        instrument_id=instrument_id,
    )


@equipment_router.put(
    "/{instrument_id}",
    response_model=InstrumentResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Instrument Asset",
)
async def update_instrument(
    instrument_id: uuid.UUID,
    payload: UpdateInstrumentRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.EQUIPMENT.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> InstrumentResponse:
    """Updates specifications or section assignment for an instrument asset."""
    return await EquipmentService.update_instrument(
        db=db,
        tenant_id=context.membership.tenant_id,
        instrument_id=instrument_id,
        payload=payload,
    )


@equipment_router.post(
    "/{instrument_id}/status",
    response_model=InstrumentResponse,
    status_code=status.HTTP_200_OK,
    summary="Transition Instrument Status",
)
async def transition_instrument_status(
    instrument_id: uuid.UUID,
    payload: InstrumentStatusTransitionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.EQUIPMENT.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> InstrumentResponse:
    """Transitions the operational state of an instrument (ACTIVE, MAINTENANCE, OUT_OF_SERVICE, DECOMMISSIONED)."""
    return await EquipmentService.transition_status(
        db=db,
        tenant_id=context.membership.tenant_id,
        instrument_id=instrument_id,
        payload=payload,
    )


@equipment_router.get(
    "/{instrument_id}/maintenance",
    response_model=MaintenanceLogListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Instrument Maintenance Logs",
)
async def list_maintenance_logs(
    instrument_id: uuid.UUID,
    event_type: str | None = Query(default=None),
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
) -> MaintenanceLogListResponse:
    """Lists historical maintenance entries recorded for an instrument."""
    return await EquipmentService.list_maintenance_logs(
        db=db,
        tenant_id=context.membership.tenant_id,
        instrument_id=instrument_id,
        event_type=event_type,
        page=page,
        page_size=page_size,
    )


@equipment_router.post(
    "/{instrument_id}/maintenance",
    response_model=MaintenanceLogResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record Instrument Maintenance Event",
)
async def create_maintenance_log(
    instrument_id: uuid.UUID,
    payload: CreateMaintenanceLogRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.EQUIPMENT.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> MaintenanceLogResponse:
    """Records a preventive, breakdown, or verification maintenance log entry."""
    return await EquipmentService.create_maintenance_log(
        db=db,
        tenant_id=context.membership.tenant_id,
        instrument_id=instrument_id,
        payload=payload,
    )
