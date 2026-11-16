"""FastAPI HTTP Router for Measurement Units and Controlled Unit Conversion Engine."""

from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.catalogues.units_schemas import (
    ConvertUnitRequest,
    ConvertUnitResponse,
    CreateMeasurementUnitRequest,
    MeasurementUnitResponse,
)
from app.modules.catalogues.units_service import MeasurementUnitService
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

units_router = APIRouter(prefix="/lab/units", tags=["Measurement Units"])


@units_router.get(
    "",
    response_model=list[MeasurementUnitResponse],
    status_code=status.HTTP_200_OK,
    summary="List Measurement Units",
    description="Returns platform master and laboratory custom measurement units.",
)
async def list_measurement_units(
    dimension: str | None = Query(
        default=None,
        description="Filter by physical dimension (LENGTH, MASS, FORCE, PRESSURE, etc.)",
    ),
    include_inactive: bool = Query(
        default=False,
        description="Include deactivated units",
    ),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> list[MeasurementUnitResponse]:
    units = await MeasurementUnitService.list_units(
        db=db,
        tenant_id=context.membership.tenant_id,
        dimension=dimension,
        include_inactive=include_inactive,
    )
    return [MeasurementUnitResponse.model_validate(u) for u in units]


@units_router.post(
    "",
    response_model=MeasurementUnitResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Custom Measurement Unit",
    description="Registers a laboratory-specific physical measurement unit with linear/affine conversion factors.",
)
async def create_measurement_unit(
    payload: CreateMeasurementUnitRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> MeasurementUnitResponse:
    unit = await MeasurementUnitService.create_unit(
        db=db,
        payload=payload,
        tenant_id=context.membership.tenant_id,
        is_system=False,
    )
    await db.commit()
    return MeasurementUnitResponse.model_validate(unit)


@units_router.post(
    "/convert",
    response_model=ConvertUnitResponse,
    status_code=status.HTTP_200_OK,
    summary="Controlled Unit Conversion",
    description="Executes deterministic conversion between two units with dimensional validation and anti-silent-mutation checks.",
)
async def convert_measurement_unit(
    payload: ConvertUnitRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
) -> ConvertUnitResponse:
    return await MeasurementUnitService.convert_unit(
        db=db,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )
