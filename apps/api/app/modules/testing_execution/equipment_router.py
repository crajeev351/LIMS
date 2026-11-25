"""FastAPI Router for Module 7 Part L7.6: Equipment Tracking, Attachments, Deviations & Device-Adapter.

Endpoints:
- POST /api/v1/lab/executions/{execution_id}/equipment: Record instrument usage with calibration verification
- GET  /api/v1/lab/executions/{execution_id}/equipment: List instruments used in execution
- POST /api/v1/lab/executions/{execution_id}/attachments: Upload test evidence / photos with magic byte validation
- GET  /api/v1/lab/executions/{execution_id}/attachments: List execution attachments
- POST /api/v1/lab/executions/{execution_id}/deviations: Record formal test method deviation
- GET  /api/v1/lab/executions/{execution_id}/deviations: List test deviations
- POST /api/v1/lab/executions/{execution_id}/device-readings: Ingest automated hardware datastream
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import (
    get_current_tenant_id,
    get_current_user_id,
    get_db,
)
from app.modules.testing_execution.equipment_schemas import (
    AttachmentUploadResponse,
    DeviceReadingIngestRequest,
    DeviceReadingIngestResponse,
    EquipmentUsageRecordRequest,
    EquipmentUsageResponse,
    TestDeviationCreateRequest,
    TestDeviationResponse,
)
from app.modules.testing_execution.equipment_service import EquipmentService

__test__ = False

equipment_router = APIRouter(
    prefix="/lab/executions/{execution_id}",
    tags=["Equipment & Devices (Module 7)"],
)


@equipment_router.post(
    "/equipment",
    response_model=EquipmentUsageResponse,
    summary="Record Instrument Usage with Calibration Verification",
)
async def record_equipment_usage(
    execution_id: uuid.UUID,
    payload: EquipmentUsageRecordRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> EquipmentUsageResponse:
    """Binds equipment to test execution and validates calibration readiness against laboratory policy."""
    return await EquipmentService.record_equipment_usage(
        db=db,
        tenant_id=tenant_id,
        execution_id=execution_id,
        user_id=user_id,
        payload=payload,
    )


@equipment_router.get(
    "/equipment",
    response_model=list[EquipmentUsageResponse],
    summary="List Equipment Used in Execution",
)
async def list_equipment_usage(
    execution_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[EquipmentUsageResponse]:
    """Returns all equipment records bound to this test execution with calibration snapshots."""
    return await EquipmentService.list_equipment_usage(
        db=db,
        tenant_id=tenant_id,
        execution_id=execution_id,
    )


@equipment_router.post(
    "/attachments",
    response_model=AttachmentUploadResponse,
    summary="Upload Test Evidence Attachment with Magic Byte Validation",
)
async def upload_test_attachment(
    execution_id: uuid.UUID,
    file: UploadFile = File(...),
    caption: str | None = Form(None),
    attachment_type: str = Form("EVIDENCE_PHOTO"),
    datasheet_record_id: uuid.UUID | None = Form(None),
    parameter_id: str | None = Form(None),
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> AttachmentUploadResponse:
    """Sniffs file magic bytes, validates allowed MIME and size limits, and persists isolated attachment."""
    content = await file.read()
    return await EquipmentService.upload_attachment(
        db=db,
        tenant_id=tenant_id,
        execution_id=execution_id,
        user_id=user_id,
        file_name=file.filename or "upload.bin",
        content_bytes=content,
        caption=caption,
        attachment_type=attachment_type,
        datasheet_record_id=datasheet_record_id,
        parameter_id=parameter_id,
    )


@equipment_router.get(
    "/attachments",
    response_model=list[AttachmentUploadResponse],
    summary="List Test Evidence Attachments",
)
async def list_test_attachments(
    execution_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[AttachmentUploadResponse]:
    """Returns all attachment evidence records for this execution."""
    return await EquipmentService.list_attachments(
        db=db,
        tenant_id=tenant_id,
        execution_id=execution_id,
    )


@equipment_router.post(
    "/deviations",
    response_model=TestDeviationResponse,
    summary="Record Test Procedure Deviation",
)
async def record_test_deviation(
    execution_id: uuid.UUID,
    payload: TestDeviationCreateRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> TestDeviationResponse:
    """Records an unexpected event or procedure deviation for technical review."""
    return await EquipmentService.record_deviation(
        db=db,
        tenant_id=tenant_id,
        execution_id=execution_id,
        user_id=user_id,
        payload=payload,
    )


@equipment_router.get(
    "/deviations",
    response_model=list[TestDeviationResponse],
    summary="List Test Deviations",
)
async def list_test_deviations(
    execution_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
) -> list[TestDeviationResponse]:
    """Lists all recorded deviations for this execution."""
    return await EquipmentService.list_deviations(
        db=db,
        tenant_id=tenant_id,
        execution_id=execution_id,
    )


@equipment_router.post(
    "/device-readings",
    response_model=DeviceReadingIngestResponse,
    summary="Ingest Automated Instrument Reading via Device Adapter",
)
async def ingest_device_reading(
    execution_id: uuid.UUID,
    payload: DeviceReadingIngestRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    user_id: uuid.UUID = Depends(get_current_user_id),
) -> DeviceReadingIngestResponse:
    """Processes hardware datastream through device adapter and populates active observation values."""
    return await EquipmentService.ingest_device_reading(
        db=db,
        tenant_id=tenant_id,
        execution_id=execution_id,
        user_id=user_id,
        payload=payload,
    )
