"""FastAPI HTTP Routers for Concurrency-Safe Document Numbering Engine."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.configuration.numbering_schemas import (
    AllocatedBatchResponse,
    AllocatedNumberResponse,
    AllocateNumberRequest,
    ConfigureNumberingSequenceRequest,
    NumberingSequenceListResponse,
    NumberingSequenceResponse,
    NumberPreviewResponse,
)
from app.modules.configuration.numbering_service import NumberingService
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

numbering_router = APIRouter(
    prefix="/lab/numbering", tags=["Laboratory Document Numbering Sequences"]
)


@numbering_router.get(
    "/sequences",
    response_model=NumberingSequenceListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Laboratory Numbering Sequences",
)
async def list_sequences(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> NumberingSequenceListResponse:
    """Lists all configured document numbering sequences for the calling laboratory."""
    return await NumberingService.list_sequences(
        db=db,
        tenant_id=context.membership.tenant_id,
    )


@numbering_router.get(
    "/sequences/{entity_type}",
    response_model=NumberingSequenceResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Numbering Sequence Configuration for Entity",
)
async def get_sequence(
    entity_type: str,
    section_id: uuid.UUID | None = Query(default=None),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> NumberingSequenceResponse:
    """Retrieves or auto-initializes the numbering sequence configuration for a specific entity type."""
    seq = await NumberingService.get_or_create_sequence(
        db=db,
        tenant_id=context.membership.tenant_id,
        entity_type=entity_type,
        lock_for_update=False,
        section_id=section_id,
    )
    today, fy_start_month = await NumberingService._get_tenant_calendar_context(
        db, context.membership.tenant_id
    )
    return NumberingService._to_response(seq, dt=today, fy_start_month=fy_start_month)


@numbering_router.put(
    "/sequences/{entity_type}",
    response_model=NumberingSequenceResponse,
    status_code=status.HTTP_200_OK,
    summary="Configure Numbering Sequence Pattern for Entity",
)
async def configure_sequence(
    entity_type: str,
    payload: ConfigureNumberingSequenceRequest,
    section_id: uuid.UUID | None = Query(default=None),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> NumberingSequenceResponse:
    """Configures prefix templates, suffixes, zero-padding, and periodic reset rules for an entity sequence."""
    return await NumberingService.configure_sequence(
        db=db,
        tenant_id=context.membership.tenant_id,
        entity_type=entity_type,
        payload=payload,
        section_id=section_id,
    )


@numbering_router.get(
    "/sequences/{entity_type}/preview",
    response_model=NumberPreviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Preview Next Number (Dry Run)",
)
async def preview_next_number(
    entity_type: str,
    section_id: uuid.UUID | None = Query(default=None),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> NumberPreviewResponse:
    """Generates a dry-run preview of the next formatted identifier without incrementing the database counter."""
    return await NumberingService.preview_next_number(
        db=db,
        tenant_id=context.membership.tenant_id,
        entity_type=entity_type,
        section_id=section_id,
    )


@numbering_router.post(
    "/sequences/{entity_type}/allocate",
    response_model=AllocatedNumberResponse,
    status_code=status.HTTP_200_OK,
    summary="Atomically Allocate Next Document Identifier",
)
async def allocate_next_number(
    entity_type: str,
    section_id: uuid.UUID | None = Query(default=None),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> AllocatedNumberResponse:
    """Atomically allocates the next sequential identifier using PostgreSQL SELECT ... FOR UPDATE."""
    return await NumberingService.allocate_next_number(
        db=db,
        tenant_id=context.membership.tenant_id,
        entity_type=entity_type,
        section_id=section_id,
    )


@numbering_router.post(
    "/sequences/{entity_type}/allocate-batch",
    response_model=AllocatedBatchResponse,
    status_code=status.HTTP_200_OK,
    summary="Atomically Allocate Contiguous Batch of Identifiers",
)
async def allocate_batch(
    entity_type: str,
    payload: AllocateNumberRequest,
    section_id: uuid.UUID | None = Query(default=None),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> AllocatedBatchResponse:
    """Atomically allocates a contiguous block of sequential document identifiers."""
    return await NumberingService.allocate_batch(
        db=db,
        tenant_id=context.membership.tenant_id,
        entity_type=entity_type,
        count=payload.count,
        section_id=section_id,
    )
