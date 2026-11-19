"""FastAPI HTTP Routers for Formula Management, Lifecycle Versioning, and Sandbox Execution."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.formulas.lifecycle_service import FormulaLifecycleService
from app.modules.formulas.schemas import (
    CreateDraftVersionRequest,
    CreateFormulaRequest,
    FormulaListResponse,
    FormulaResponse,
    FormulaVersionResponse,
    PublishFormulaVersionRequest,
    SandboxExecutionRequest,
    SandboxExecutionResponse,
    UpdateFormulaDraftRequest,
)
from app.modules.platform.models import PlatformAdmin
from app.modules.super_admin.permissions import get_current_super_admin
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

formulas_router = APIRouter(prefix="/lab/formulas", tags=["Formula Lifecycle & Sandbox"])
super_admin_formulas_router = APIRouter(
    prefix="/super-admin/formulas", tags=["Super Admin Platform Formulas"]
)


# ------------------------------------------------------------------------------
# Lab Portal Endpoints
# ------------------------------------------------------------------------------


@formulas_router.get(
    "",
    response_model=FormulaListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Calculation Formulas",
)
async def list_formulas(
    search: str | None = Query(default=None, description="Search keyword in code or name"),
    is_active: bool | None = Query(default=True, description="Filter active status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> FormulaListResponse:
    return await FormulaLifecycleService.list_formulas(
        db=db,
        tenant_id=context.membership.tenant_id,
        search=search,
        is_active=is_active,
        page=page,
        page_size=page_size,
    )


@formulas_router.get(
    "/{formula_id}",
    response_model=FormulaResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Calculation Formula Details",
)
async def get_formula(
    formula_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> FormulaResponse:
    return await FormulaLifecycleService.get_formula(
        db=db,
        formula_id=formula_id,
        tenant_id=context.membership.tenant_id,
    )


@formulas_router.post(
    "",
    response_model=FormulaResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Custom Laboratory Formula",
)
async def create_custom_formula(
    payload: CreateFormulaRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> FormulaResponse:
    return await FormulaLifecycleService.create_formula(
        db=db,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )


@formulas_router.post(
    "/sandbox",
    response_model=SandboxExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Ad-Hoc Sandbox Evaluation",
)
async def run_adhoc_sandbox(
    payload: SandboxExecutionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> SandboxExecutionResponse:
    return await FormulaLifecycleService.execute_sandbox(
        db=db,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )


@formulas_router.post(
    "/{formula_id}/versions/{version_id}/sandbox",
    response_model=SandboxExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Version-Specific Sandbox Evaluation",
)
async def run_version_sandbox(
    formula_id: uuid.UUID,
    version_id: uuid.UUID,
    payload: SandboxExecutionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> SandboxExecutionResponse:
    return await FormulaLifecycleService.execute_sandbox(
        db=db,
        payload=payload,
        formula_id=formula_id,
        version_id=version_id,
        tenant_id=context.membership.tenant_id,
    )


@formulas_router.post(
    "/{formula_id}/versions",
    response_model=FormulaVersionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create New Revision Draft Version",
)
async def create_new_draft(
    formula_id: uuid.UUID,
    payload: CreateDraftVersionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> FormulaVersionResponse:
    return await FormulaLifecycleService.create_new_draft_version(
        db=db,
        formula_id=formula_id,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )


@formulas_router.put(
    "/{formula_id}/versions/{version_id}",
    response_model=FormulaVersionResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Unlocked Draft Version",
)
async def update_draft_version(
    formula_id: uuid.UUID,
    version_id: uuid.UUID,
    payload: UpdateFormulaDraftRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> FormulaVersionResponse:
    return await FormulaLifecycleService.update_draft_version(
        db=db,
        formula_id=formula_id,
        version_id=version_id,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )


@formulas_router.post(
    "/{formula_id}/versions/{version_id}/publish",
    response_model=FormulaResponse,
    status_code=status.HTTP_200_OK,
    summary="Approve, Lock & Publish Formula Version",
)
async def publish_version(
    formula_id: uuid.UUID,
    version_id: uuid.UUID,
    payload: PublishFormulaVersionRequest | None = None,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> FormulaResponse:
    return await FormulaLifecycleService.publish_version(
        db=db,
        formula_id=formula_id,
        version_id=version_id,
        user_id=context.user.id,
        change_summary=payload.change_summary if payload else None,
        tenant_id=context.membership.tenant_id,
    )


@formulas_router.delete(
    "/{formula_id}/versions/{version_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Draft Formula Version",
)
async def delete_draft_version(
    formula_id: uuid.UUID,
    version_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.DELETE.value,
        )
    ),
) -> None:
    await FormulaLifecycleService.delete_draft_version(
        db=db,
        formula_id=formula_id,
        version_id=version_id,
        tenant_id=context.membership.tenant_id,
    )


@formulas_router.delete(
    "/{formula_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Laboratory Formula",
)
async def delete_formula(
    formula_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.DELETE.value,
        )
    ),
) -> None:
    await FormulaLifecycleService.delete_formula(
        db=db,
        formula_id=formula_id,
        tenant_id=context.membership.tenant_id,
    )


# ------------------------------------------------------------------------------
# Super Admin Portal Endpoints
# ------------------------------------------------------------------------------


@super_admin_formulas_router.get(
    "",
    response_model=FormulaListResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: List Platform Formulas",
)
async def super_admin_list_formulas(
    search: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> FormulaListResponse:
    return await FormulaLifecycleService.list_formulas(
        db=db,
        tenant_id=None,
        search=search,
        is_active=is_active,
        page=page,
        page_size=page_size,
    )


@super_admin_formulas_router.get(
    "/{formula_id}",
    response_model=FormulaResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: Get Platform Formula",
)
async def super_admin_get_formula(
    formula_id: uuid.UUID,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> FormulaResponse:
    return await FormulaLifecycleService.get_formula(
        db=db,
        formula_id=formula_id,
        tenant_id=None,
    )


@super_admin_formulas_router.post(
    "",
    response_model=FormulaResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Super Admin: Create Platform Formula",
)
async def super_admin_create_formula(
    payload: CreateFormulaRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> FormulaResponse:
    return await FormulaLifecycleService.create_formula(
        db=db,
        payload=payload,
        tenant_id=None,
    )


@super_admin_formulas_router.post(
    "/sandbox",
    response_model=SandboxExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: Run Ad-Hoc Sandbox",
)
@super_admin_formulas_router.post(
    "/sandbox/execute",
    response_model=SandboxExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: Run Ad-Hoc Sandbox (Alias)",
)
async def super_admin_run_sandbox(
    payload: SandboxExecutionRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> SandboxExecutionResponse:
    return await FormulaLifecycleService.execute_sandbox(
        db=db,
        payload=payload,
        tenant_id=None,
    )


@super_admin_formulas_router.post(
    "/{formula_id}/versions/{version_id}/sandbox",
    response_model=SandboxExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: Run Version Sandbox",
)
async def super_admin_run_version_sandbox(
    formula_id: uuid.UUID,
    version_id: uuid.UUID,
    payload: SandboxExecutionRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> SandboxExecutionResponse:
    return await FormulaLifecycleService.execute_sandbox(
        db=db,
        payload=payload,
        formula_id=formula_id,
        version_id=version_id,
        tenant_id=None,
    )


@super_admin_formulas_router.post(
    "/{formula_id}/versions",
    response_model=FormulaVersionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Super Admin: Create New Revision Draft Version",
)
async def super_admin_create_draft(
    formula_id: uuid.UUID,
    payload: CreateDraftVersionRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> FormulaVersionResponse:
    return await FormulaLifecycleService.create_new_draft_version(
        db=db,
        formula_id=formula_id,
        payload=payload,
        tenant_id=None,
    )


@super_admin_formulas_router.put(
    "/{formula_id}/versions/{version_id}",
    response_model=FormulaVersionResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: Update Unlocked Draft Version",
)
async def super_admin_update_draft(
    formula_id: uuid.UUID,
    version_id: uuid.UUID,
    payload: UpdateFormulaDraftRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> FormulaVersionResponse:
    return await FormulaLifecycleService.update_draft_version(
        db=db,
        formula_id=formula_id,
        version_id=version_id,
        payload=payload,
        tenant_id=None,
    )


@super_admin_formulas_router.post(
    "/{formula_id}/versions/{version_id}/publish",
    response_model=FormulaResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: Publish Platform Formula Version",
)
async def super_admin_publish_version(
    formula_id: uuid.UUID,
    version_id: uuid.UUID,
    payload: PublishFormulaVersionRequest | None = None,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> FormulaResponse:
    return await FormulaLifecycleService.publish_version(
        db=db,
        formula_id=formula_id,
        version_id=version_id,
        user_id=None,
        change_summary=payload.change_summary if payload else None,
        tenant_id=None,
    )


@super_admin_formulas_router.delete(
    "/{formula_id}/versions/{version_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Super Admin: Delete Draft Version",
)
async def super_admin_delete_draft(
    formula_id: uuid.UUID,
    version_id: uuid.UUID,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> None:
    await FormulaLifecycleService.delete_draft_version(
        db=db,
        formula_id=formula_id,
        version_id=version_id,
        tenant_id=None,
    )


@super_admin_formulas_router.delete(
    "/{formula_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Super Admin: Delete Platform Formula",
)
async def super_admin_delete_formula(
    formula_id: uuid.UUID,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> None:
    await FormulaLifecycleService.delete_formula(
        db=db,
        formula_id=formula_id,
        tenant_id=None,
    )
