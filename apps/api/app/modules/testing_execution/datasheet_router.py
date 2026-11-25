"""FastAPI Router for Module 7 Part L7.3: Dynamic Datasheet Engine & Autosave Drafts.

Endpoints:
- GET  /api/v1/lab/datasheets/{datasheet_id}/render: Pinned template schema + observation draft + ETag
- POST /api/v1/lab/datasheets/{datasheet_id}/draft: Autosave draft observations with optimistic locking
- GET  /api/v1/lab/datasheets/{datasheet_id}/history: Field-level mutation audit trail
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import (
    get_current_tenant_id,
    get_current_user_id,
    get_db,
)
from app.modules.testing_execution.calculation_schemas import (
    CalculationTriggerRequest,
    DatasheetCalculationResponse,
    DatasheetValidationResponse,
)
from app.modules.testing_execution.calculation_service import CalculationService
from app.modules.testing_execution.datasheet_schemas import (
    DatasheetDraftSaveRequest,
    DatasheetFieldHistoryResponse,
    DatasheetRenderSchemaResponse,
)
from app.modules.testing_execution.datasheet_service import DatasheetService

__test__ = False

datasheet_router = APIRouter(
    prefix="/lab/datasheets",
    tags=["Datasheet Engine (Module 7)"],
)


@datasheet_router.get(
    "/{datasheet_id}/render",
    response_model=DatasheetRenderSchemaResponse,
    summary="Get Dynamic Datasheet Rendering Schema & Active Draft",
)
async def get_datasheet_render(
    datasheet_id: uuid.UUID,
    response: Response,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> DatasheetRenderSchemaResponse:
    """Returns dynamic layout parameters, pinned template metadata, and active draft values with ETag."""
    result = await DatasheetService.get_datasheet_render_schema(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
    )
    response.headers["ETag"] = f'W/"{result.version}"'
    return result


@datasheet_router.post(
    "/{datasheet_id}/draft",
    response_model=DatasheetRenderSchemaResponse,
    summary="Autosave Datasheet Draft Observations",
)
async def save_datasheet_draft(
    datasheet_id: uuid.UUID,
    payload: DatasheetDraftSaveRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> DatasheetRenderSchemaResponse:
    """Autosaves draft field values and tabular observations with optimistic concurrency control."""
    result = await DatasheetService.save_draft(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
        user_id=user_id,
        payload=payload,
    )
    response.headers["ETag"] = f'W/"{result.version}"'
    return result


@datasheet_router.get(
    "/{datasheet_id}/history",
    response_model=list[DatasheetFieldHistoryResponse],
    summary="Get Field Modification Audit History",
)
async def get_datasheet_field_history(
    datasheet_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[DatasheetFieldHistoryResponse]:
    """Returns complete field modification audit trail documenting all changes, timestamps, and authors."""
    return await DatasheetService.get_field_history(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
    )


@datasheet_router.post(
    "/{datasheet_id}/calculate",
    response_model=DatasheetCalculationResponse,
    summary="Execute Pinned Formula AST Evaluation on Datasheet Observations",
)
async def calculate_datasheet(
    datasheet_id: uuid.UUID,
    payload: CalculationTriggerRequest | None = None,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> DatasheetCalculationResponse:
    """Executes safe mathematical evaluation with arbitrary-precision Decimal arithmetic and records calculation ledger."""
    return await CalculationService.calculate_datasheet(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
        user_id=user_id,
        payload=payload,
    )


@datasheet_router.post(
    "/{datasheet_id}/validate",
    response_model=DatasheetValidationResponse,
    summary="Execute Full Pre-Submission Validation Matrix",
)
async def validate_datasheet(
    datasheet_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> DatasheetValidationResponse:
    """Validates required observations, numeric ranges, and calculated outcomes against laboratory quality policies."""
    return await CalculationService.validate_datasheet(
        db=db,
        tenant_id=tenant_id,
        datasheet_id=datasheet_id,
        user_id=user_id,
    )
