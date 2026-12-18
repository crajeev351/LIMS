"""FastAPI HTTP Routers for Laboratory Test Activation, Pricing Engine, and Customer Contracts."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError
from app.infrastructure.db.engine import get_db_session
from app.modules.access_control.dependencies import require_any_permission, require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.catalogues.lab_test_schemas import (
    AssignTestFormulaRequest,
    CreatePricingRuleRequest,
    EnableMasterTestRequest,
    LaboratoryEnabledTestListResponse,
    LaboratoryEnabledTestResponse,
    PriceQuoteCalculationRequest,
    PriceQuoteCalculationResponse,
    TestPricingRuleResponse,
    UpdateEnabledTestRequest,
    UpdatePricingRuleRequest,
)
from app.modules.catalogues.lab_test_service import LabTestService
from app.modules.catalogues.master_test_schemas import SyncMasterTestsToLabsResponse
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

lab_tests_router = APIRouter(
    prefix="/lab/catalogue/tests", tags=["Laboratory Enabled Tests & Pricing"]
)
lab_quote_router = APIRouter(prefix="/lab/catalogue", tags=["Laboratory Enabled Tests & Pricing"])


@lab_tests_router.get(
    "",
    response_model=LaboratoryEnabledTestListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Laboratory Activated Tests",
)
async def list_enabled_tests(
    section_id: uuid.UUID | None = Query(default=None),
    is_enabled: bool | None = Query(default=True),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_any_permission(
            (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
            (PermissionModule.DATASHEETS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        )
    ),
) -> LaboratoryEnabledTestListResponse:
    """Lists tests activated for the calling laboratory."""
    return await LabTestService.list_enabled_tests(
        db=db,
        tenant_id=context.membership.tenant_id,
        laboratory_id=context.membership.laboratory_id,
        section_id=section_id,
        is_enabled=is_enabled,
        search=search,
        page=page,
        page_size=page_size,
    )


@lab_tests_router.post(
    "/sync-platform",
    response_model=SyncMasterTestsToLabsResponse,
    status_code=status.HTTP_200_OK,
    summary="Sync Curated Platform Master Tests into Laboratory Catalogue",
)
async def sync_platform_tests_for_current_lab(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> SyncMasterTestsToLabsResponse:
    summary = await LabTestService.sync_platform_tests_for_lab(
        db=db,
        tenant_id=context.tenant_id,
    )
    await db.commit()
    return SyncMasterTestsToLabsResponse(**summary)


@lab_tests_router.get(
    "/{enabled_test_id}",
    response_model=LaboratoryEnabledTestResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Laboratory Activated Test by ID",
)
async def get_enabled_test(
    enabled_test_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_any_permission(
            (PermissionModule.REPORTS.value, PermissionAction.VIEW.value),
            (PermissionModule.DATASHEETS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
        )
    ),
) -> LaboratoryEnabledTestResponse:
    """Retrieves activated test item parameters and pricing."""
    return await LabTestService.get_enabled_test(
        db=db,
        tenant_id=context.membership.tenant_id,
        enabled_test_id=enabled_test_id,
    )


@lab_tests_router.post(
    "",
    response_model=LaboratoryEnabledTestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Activate Master Test in Laboratory Catalogue",
)
async def enable_master_test(
    payload: EnableMasterTestRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> LaboratoryEnabledTestResponse:
    """Enables a master test in the laboratory facility with base pricing and SAC parameters."""
    return await LabTestService.enable_master_test(
        db=db,
        tenant_id=context.membership.tenant_id,
        laboratory_id=context.membership.laboratory_id,
        payload=payload,
    )


@lab_tests_router.put(
    "/{enabled_test_id}",
    response_model=LaboratoryEnabledTestResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Activated Test Parameters and Base Pricing",
)
async def update_enabled_test(
    enabled_test_id: uuid.UUID,
    payload: UpdateEnabledTestRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> LaboratoryEnabledTestResponse:
    """Modifies activated test turnaround time, section, SAC code, or pricing."""
    return await LabTestService.update_enabled_test(
        db=db,
        tenant_id=context.membership.tenant_id,
        enabled_test_id=enabled_test_id,
        payload=payload,
    )


@lab_tests_router.delete(
    "/{enabled_test_id}",
    response_model=LaboratoryEnabledTestResponse,
    status_code=status.HTTP_200_OK,
    summary="Deactivate Enabled Test",
)
async def disable_enabled_test(
    enabled_test_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.DELETE.value,
        )
    ),
) -> LaboratoryEnabledTestResponse:
    """Disables the test in the laboratory while retaining historical records."""
    return await LabTestService.disable_enabled_test(
        db=db,
        tenant_id=context.membership.tenant_id,
        enabled_test_id=enabled_test_id,
    )


# ------------------------------------------------------------------------------
# Contractual Pricing Rules Endpoints
# ------------------------------------------------------------------------------


@lab_tests_router.get(
    "/{enabled_test_id}/pricing-rules",
    response_model=list[TestPricingRuleResponse],
    status_code=status.HTTP_200_OK,
    summary="List Contractual Pricing Rules for Test",
)
async def list_pricing_rules(
    enabled_test_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> list[TestPricingRuleResponse]:
    """Lists customer-specific contracted price overrides for an enabled test."""
    return await LabTestService.list_pricing_rules(
        db=db,
        tenant_id=context.membership.tenant_id,
        enabled_test_id=enabled_test_id,
    )


@lab_tests_router.post(
    "/{enabled_test_id}/pricing-rules",
    response_model=TestPricingRuleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add Contractual Pricing Rule",
)
async def create_pricing_rule(
    enabled_test_id: uuid.UUID,
    payload: CreatePricingRuleRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.CREATE.value,
        )
    ),
) -> TestPricingRuleResponse:
    """Creates a customer contractual price override (enforcing floor price constraint)."""
    return await LabTestService.create_pricing_rule(
        db=db,
        tenant_id=context.membership.tenant_id,
        enabled_test_id=enabled_test_id,
        payload=payload,
    )


@lab_tests_router.put(
    "/{enabled_test_id}/pricing-rules/{rule_id}",
    response_model=TestPricingRuleResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Contractual Pricing Rule",
)
async def update_pricing_rule(
    enabled_test_id: uuid.UUID,
    rule_id: uuid.UUID,
    payload: UpdatePricingRuleRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.EDIT.value,
        )
    ),
) -> TestPricingRuleResponse:
    """Updates a customer contractual pricing rule."""
    return await LabTestService.update_pricing_rule(
        db=db,
        tenant_id=context.membership.tenant_id,
        rule_id=rule_id,
        payload=payload,
    )


@lab_tests_router.delete(
    "/{enabled_test_id}/pricing-rules/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Contractual Pricing Rule",
)
async def delete_pricing_rule(
    enabled_test_id: uuid.UUID,
    rule_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.DELETE.value,
        )
    ),
) -> None:
    """Deletes a customer contractual pricing rule."""
    await LabTestService.delete_pricing_rule(
        db=db,
        tenant_id=context.membership.tenant_id,
        rule_id=rule_id,
    )


@lab_tests_router.put(
    "/{enabled_test_id}/formula",
    response_model=LaboratoryEnabledTestResponse,
    status_code=status.HTTP_200_OK,
    summary="Link or Update Calculation Formula for Enabled Test",
)
async def assign_enabled_test_formula(
    enabled_test_id: uuid.UUID,
    payload: AssignTestFormulaRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
) -> LaboratoryEnabledTestResponse:
    """Links a calculation formula to a lab test and syncs unlocked active datasheets."""
    from app.modules.testing_execution.service import ExecutionService

    is_authorized = await ExecutionService.is_user_supervisor_or_admin(
        db=db,
        tenant_id=context.membership.tenant_id,
        user_id=context.user.id,
    )
    if not is_authorized:
        raise ForbiddenError(
            "Only Lab Administrators or Technical/Quality Managers can link formulas to tests."
        )
    res = await LabTestService.assign_formula_to_enabled_test(
        db=db,
        tenant_id=context.membership.tenant_id,
        enabled_test_id=enabled_test_id,
        formula_id=payload.formula_id,
        sync_active_drafts=payload.sync_active_drafts,
    )
    await db.commit()
    return res


# ------------------------------------------------------------------------------
# Dynamic Price Quote Calculation Endpoint
# ------------------------------------------------------------------------------


@lab_quote_router.post(
    "/calculate-quote",
    response_model=PriceQuoteCalculationResponse,
    status_code=status.HTTP_200_OK,
    summary="Calculate Dynamic Test Price Quote and Tax Breakdown",
)
async def calculate_quote(
    payload: PriceQuoteCalculationRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(
            PermissionModule.SETTINGS.value,
            PermissionAction.VIEW.value,
        )
    ),
) -> PriceQuoteCalculationResponse:
    """Dynamically resolves customer contracts, computes SAC, subtotal, and GST."""
    return await LabTestService.calculate_price_quote(
        db=db,
        tenant_id=context.membership.tenant_id,
        laboratory_id=context.membership.laboratory_id,
        payload=payload,
    )
