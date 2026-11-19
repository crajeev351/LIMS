"""FastAPI HTTP Routers for Laboratory Profile, General Operational Settings, and Section Preferences."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.configuration.settings_schemas import (
    ConfigurationOptionsResponse,
    FullLaboratorySettingsResponse,
    LaboratoryOperationalSettingsResponse,
    LaboratoryProfileResponse,
    SectionOperationalSettingsResponse,
    UpdateLaboratoryOperationalSettingsRequest,
    UpdateLaboratoryProfileRequest,
    UpdateSectionOperationalSettingsRequest,
)
from app.modules.configuration.settings_service import SettingsService
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

settings_router = APIRouter(prefix="/lab/settings", tags=["Laboratory Configuration & Settings"])


@settings_router.get(
    "/options",
    response_model=ConfigurationOptionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Laboratory Configuration Metadata and Dropdown Options",
)
async def get_configuration_options(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> ConfigurationOptionsResponse:
    """Provides dynamic dropdown options for timezones, formats, currencies, modes, and numbering defaults."""
    return SettingsService.get_configuration_options()


@settings_router.get(
    "",
    response_model=FullLaboratorySettingsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Consolidated Laboratory Profile and Operational Settings",
)
async def get_full_settings(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> FullLaboratorySettingsResponse:
    """Retrieves consolidated organization profile and operational preferences."""
    return await SettingsService.get_full_settings(
        db=db,
        tenant_id=context.membership.tenant_id,
        laboratory_id=context.membership.laboratory_id,
    )


@settings_router.get(
    "/profile",
    response_model=LaboratoryProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Laboratory Profile Information",
)
async def get_profile(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> LaboratoryProfileResponse:
    """Retrieves laboratory organization profile and trade address."""
    full = await SettingsService.get_full_settings(
        db=db,
        tenant_id=context.membership.tenant_id,
        laboratory_id=context.membership.laboratory_id,
    )
    return full.profile


@settings_router.put(
    "/profile",
    response_model=LaboratoryProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Laboratory Profile Information",
)
async def update_profile(
    payload: UpdateLaboratoryProfileRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> LaboratoryProfileResponse:
    """Updates laboratory organization details, GSTIN, PAN, and contacts."""
    return await SettingsService.update_profile(
        db=db,
        tenant_id=context.membership.tenant_id,
        laboratory_id=context.membership.laboratory_id,
        payload=payload,
        user_id=context.user.id,
    )


@settings_router.get(
    "/general",
    response_model=LaboratoryOperationalSettingsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Laboratory Operational Settings",
)
@settings_router.get(
    "/operations",
    response_model=LaboratoryOperationalSettingsResponse,
    status_code=status.HTTP_200_OK,
    include_in_schema=False,
)
async def get_operational_settings(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> LaboratoryOperationalSettingsResponse:
    """Retrieves timezone, date format, currency, and NABL accreditation details."""
    return await SettingsService.get_or_create_operational_settings(
        db=db,
        tenant_id=context.membership.tenant_id,
        laboratory_id=context.membership.laboratory_id,
    )


@settings_router.put(
    "/general",
    response_model=LaboratoryOperationalSettingsResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Laboratory Operational Settings",
)
@settings_router.put(
    "/operations",
    response_model=LaboratoryOperationalSettingsResponse,
    status_code=status.HTTP_200_OK,
    include_in_schema=False,
)
async def update_operational_settings(
    payload: UpdateLaboratoryOperationalSettingsRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> LaboratoryOperationalSettingsResponse:
    """Updates timezone, fiscal year start, currency, and accreditation validity."""
    return await SettingsService.update_operational_settings(
        db=db,
        tenant_id=context.membership.tenant_id,
        laboratory_id=context.membership.laboratory_id,
        payload=payload,
        user_id=context.user.id,
    )


@settings_router.get(
    "/sections",
    response_model=list[SectionOperationalSettingsResponse],
    status_code=status.HTTP_200_OK,
    summary="List Operational Preferences for All Sections",
)
async def list_sections(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> list[SectionOperationalSettingsResponse]:
    """Lists operational preferences and prefixes for all sections."""
    return await SettingsService.list_sections_settings(
        db=db,
        tenant_id=context.membership.tenant_id,
        laboratory_id=context.membership.laboratory_id,
    )


@settings_router.get(
    "/sections/{section_id}",
    response_model=SectionOperationalSettingsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Section Operational Preferences",
)
async def get_section(
    section_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> SectionOperationalSettingsResponse:
    """Retrieves operational preferences for a specific testing section."""
    return await SettingsService.get_section_settings(
        db=db,
        tenant_id=context.membership.tenant_id,
        section_id=section_id,
    )


@settings_router.put(
    "/sections/{section_id}",
    response_model=SectionOperationalSettingsResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Section Operational Preferences",
)
async def update_section(
    section_id: uuid.UUID,
    payload: UpdateSectionOperationalSettingsRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> SectionOperationalSettingsResponse:
    """Updates sample numbering prefix, default test IDs, and parameters for a section."""
    return await SettingsService.update_section_settings(
        db=db,
        tenant_id=context.membership.tenant_id,
        section_id=section_id,
        payload=payload,
    )
