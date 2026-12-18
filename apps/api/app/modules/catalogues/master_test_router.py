"""FastAPI HTTP Router for Central Master Test Catalogue Management."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.access_control.dependencies import require_any_permission, require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.catalogues.master_test_schemas import (
    CreateMasterTestRequest,
    MasterTestListResponse,
    MasterTestResponse,
    SyncMasterTestsToLabsResponse,
    TestDiscipline,
    UpdateMasterTestRequest,
)
from app.modules.catalogues.master_test_service import MasterTestService
from app.modules.platform.models import PlatformAdmin
from app.modules.super_admin.permissions import get_current_super_admin
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

master_tests_router = APIRouter(prefix="/lab/master-tests", tags=["Master Test Catalogue"])
super_admin_master_tests_router = APIRouter(
    prefix="/super-admin/master-tests", tags=["Super Admin Master Tests"]
)


# ------------------------------------------------------------------------------
# Lab Portal Endpoints
# ------------------------------------------------------------------------------


@master_tests_router.get(
    "",
    response_model=MasterTestListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Master Tests",
    description="Returns platform-standard and tenant-custom tests available in the catalogue.",
)
async def list_master_tests(
    discipline: TestDiscipline | None = Query(
        default=None,
        description="Filter by testing discipline",
    ),
    sub_discipline: str | None = Query(
        default=None,
        description="Filter by sub-discipline",
    ),
    search: str | None = Query(
        default=None,
        description="Search keyword in code or name",
    ),
    is_active: bool | None = Query(
        default=True,
        description="Filter active operational status",
    ),
    page: int = Query(default=1, ge=1, description="Page index"),
    page_size: int = Query(default=50, ge=1, le=500, description="Items per page"),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
) -> MasterTestListResponse:
    return await MasterTestService.list_master_tests(
        db=db,
        tenant_id=context.membership.tenant_id,
        discipline=discipline.value if discipline else None,
        sub_discipline=sub_discipline,
        search=search,
        is_active=is_active,
        page=page,
        page_size=page_size,
    )


@master_tests_router.get(
    "/{test_id}",
    response_model=MasterTestResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Master Test Details",
)
async def get_master_test(
    test_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_any_permission(
            (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
            (PermissionModule.DATASHEETS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        )
    ),
) -> MasterTestResponse:
    return await MasterTestService.get_master_test(
        db=db,
        test_id=test_id,
        tenant_id=context.membership.tenant_id,
    )


@master_tests_router.post(
    "",
    response_model=MasterTestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Custom Laboratory Test",
)
async def create_custom_test(
    payload: CreateMasterTestRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> MasterTestResponse:
    return await MasterTestService.create_master_test(
        db=db,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )


@master_tests_router.put(
    "/{test_id}",
    response_model=MasterTestResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Custom Laboratory Test",
)
async def update_custom_test(
    test_id: uuid.UUID,
    payload: UpdateMasterTestRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> MasterTestResponse:
    return await MasterTestService.update_master_test(
        db=db,
        test_id=test_id,
        payload=payload,
        tenant_id=context.membership.tenant_id,
    )


@master_tests_router.delete(
    "/{test_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Custom Laboratory Test",
)
async def delete_custom_test(
    test_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.DELETE.value,
        )
    ),
) -> None:
    await MasterTestService.delete_master_test(
        db=db,
        test_id=test_id,
        tenant_id=context.membership.tenant_id,
    )
    await db.commit()


# ------------------------------------------------------------------------------
# Super Admin Portal Endpoints
# ------------------------------------------------------------------------------


@super_admin_master_tests_router.get(
    "",
    response_model=MasterTestListResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: List Platform Master Tests",
)
async def super_admin_list_tests(
    discipline: TestDiscipline | None = Query(default=None),
    sub_discipline: str | None = Query(default=None),
    search: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
    db: AsyncSession = Depends(get_db_session),
) -> MasterTestListResponse:
    return await MasterTestService.list_master_tests(
        db=db,
        tenant_id=None,
        discipline=discipline.value if discipline else None,
        sub_discipline=sub_discipline,
        search=search,
        is_active=is_active,
        page=page,
        page_size=page_size,
    )


@super_admin_master_tests_router.post(
    "/sync-to-labs",
    response_model=SyncMasterTestsToLabsResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: Sync Curated Platform Master Tests to Active Labs",
)
async def sync_platform_master_tests_to_labs(
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> SyncMasterTestsToLabsResponse:
    summary = await MasterTestService.sync_master_tests_to_labs(db=db)
    await db.commit()
    return SyncMasterTestsToLabsResponse(**summary)


@super_admin_master_tests_router.get(
    "/{test_id}",
    response_model=MasterTestResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: Get Platform Master Test",
)
async def super_admin_get_test(
    test_id: uuid.UUID,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> MasterTestResponse:
    return await MasterTestService.get_master_test(
        db=db,
        test_id=test_id,
        tenant_id=None,
    )


@super_admin_master_tests_router.post(
    "",
    response_model=MasterTestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Super Admin: Create Platform Master Test",
)
async def super_admin_create_test(
    payload: CreateMasterTestRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> MasterTestResponse:
    return await MasterTestService.create_master_test(
        db=db,
        payload=payload,
        tenant_id=None,
    )


@super_admin_master_tests_router.put(
    "/{test_id}",
    response_model=MasterTestResponse,
    status_code=status.HTTP_200_OK,
    summary="Super Admin: Update Platform Master Test",
)
async def super_admin_update_test(
    test_id: uuid.UUID,
    payload: UpdateMasterTestRequest,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> MasterTestResponse:
    return await MasterTestService.update_master_test(
        db=db,
        test_id=test_id,
        payload=payload,
        tenant_id=None,
    )


@super_admin_master_tests_router.delete(
    "/{test_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Super Admin: Delete Platform Master Test",
)
async def super_admin_delete_test(
    test_id: uuid.UUID,
    _admin: PlatformAdmin = Depends(get_current_super_admin),
    db: AsyncSession = Depends(get_db_session),
) -> None:
    await MasterTestService.delete_master_test(
        db=db,
        test_id=test_id,
        tenant_id=None,
    )
    await db.commit()
