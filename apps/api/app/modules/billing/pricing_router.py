"""FastAPI HTTP Router for Module 9 Part L9.3 — Extended Pricing, Extra Charges, Snapshots & Billables."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_db_session
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.billing.pricing_schemas import (
    BillableItemListResponse,
    BillingTriggerPolicyResponse,
    BillingTriggerPolicyUpdateRequest,
    ExtendedPricingRuleCreateRequest,
    ExtendedPricingRuleResponse,
    ExtendedPricingRuleUpdateRequest,
    PricingChargeRuleCreateRequest,
    PricingChargeRuleResponse,
    PricingChargeRuleUpdateRequest,
    PricingPreviewRequest,
    PricingPreviewResponse,
    ServicePricingSnapshotResponse,
)
from app.modules.billing.pricing_service import PricingEngineService
from app.modules.catalogues.lab_test_schemas import LaboratoryEnabledTestListResponse
from app.modules.catalogues.lab_test_service import LabTestService
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

router = APIRouter(prefix="/billing/pricing", tags=["Billing Pricing & Charge Engine"])


@router.get("/tests", response_model=LaboratoryEnabledTestListResponse)
async def list_billing_enabled_tests(
    section_id: uuid.UUID | None = Query(default=None),
    is_enabled: bool | None = Query(default=True),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=200),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> LaboratoryEnabledTestListResponse:
    """List laboratory enabled tests for Finance/Billing pricing & invoice configuration."""
    await set_tenant_context(db, context.tenant_id)
    return await LabTestService.list_enabled_tests(
        db=db,
        tenant_id=context.tenant_id,
        laboratory_id=context.membership.laboratory_id,
        section_id=section_id,
        is_enabled=is_enabled,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.get("/rules", response_model=list[ExtendedPricingRuleResponse])
async def list_pricing_rules(
    laboratory_enabled_test_id: uuid.UUID | None = Query(default=None),
    pricing_dimension: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[ExtendedPricingRuleResponse]:
    await set_tenant_context(db, context.tenant_id)
    rows = await PricingEngineService.list_pricing_rules(
        db,
        context.tenant_id,
        laboratory_enabled_test_id=laboratory_enabled_test_id,
        pricing_dimension=pricing_dimension,
        is_active=is_active,
    )
    return [ExtendedPricingRuleResponse.model_validate(r) for r in rows]


@router.post(
    "/rules",
    response_model=ExtendedPricingRuleResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_pricing_rule(
    payload: ExtendedPricingRuleCreateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> ExtendedPricingRuleResponse:
    await set_tenant_context(db, context.tenant_id)
    row = await PricingEngineService.create_pricing_rule(
        db, context.tenant_id, context.user.id, payload
    )
    return ExtendedPricingRuleResponse.model_validate(row)


@router.patch("/rules/{rule_id}", response_model=ExtendedPricingRuleResponse)
async def update_pricing_rule(
    rule_id: uuid.UUID,
    payload: ExtendedPricingRuleUpdateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> ExtendedPricingRuleResponse:
    await set_tenant_context(db, context.tenant_id)
    row = await PricingEngineService.update_pricing_rule(
        db, context.tenant_id, context.user.id, rule_id, payload
    )
    return ExtendedPricingRuleResponse.model_validate(row)


@router.get("/charge-rules", response_model=list[PricingChargeRuleResponse])
async def list_charge_rules(
    is_active: bool | None = Query(default=None),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[PricingChargeRuleResponse]:
    await set_tenant_context(db, context.tenant_id)
    rows = await PricingEngineService.list_charge_rules(db, context.tenant_id, is_active=is_active)
    return [PricingChargeRuleResponse.model_validate(r) for r in rows]


@router.post(
    "/charge-rules",
    response_model=PricingChargeRuleResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_charge_rule(
    payload: PricingChargeRuleCreateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> PricingChargeRuleResponse:
    await set_tenant_context(db, context.tenant_id)
    row = await PricingEngineService.create_charge_rule(
        db, context.tenant_id, context.user.id, payload
    )
    return PricingChargeRuleResponse.model_validate(row)


@router.patch("/charge-rules/{rule_id}", response_model=PricingChargeRuleResponse)
async def update_charge_rule(
    rule_id: uuid.UUID,
    payload: PricingChargeRuleUpdateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> PricingChargeRuleResponse:
    await set_tenant_context(db, context.tenant_id)
    row = await PricingEngineService.update_charge_rule(
        db, context.tenant_id, context.user.id, rule_id, payload
    )
    return PricingChargeRuleResponse.model_validate(row)


@router.get("/trigger-policy", response_model=BillingTriggerPolicyResponse)
async def get_trigger_policy(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> BillingTriggerPolicyResponse:
    await set_tenant_context(db, context.tenant_id)
    policy = await PricingEngineService.get_trigger_policy(db, context.tenant_id)
    return BillingTriggerPolicyResponse.model_validate(policy)


@router.put("/trigger-policy", response_model=BillingTriggerPolicyResponse)
async def update_trigger_policy(
    payload: BillingTriggerPolicyUpdateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> BillingTriggerPolicyResponse:
    await set_tenant_context(db, context.tenant_id)
    policy = await PricingEngineService.update_trigger_policy(
        db, context.tenant_id, context.user.id, payload
    )
    return BillingTriggerPolicyResponse.model_validate(policy)


@router.post("/preview", response_model=PricingPreviewResponse)
async def preview_pricing(
    payload: PricingPreviewRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> PricingPreviewResponse:
    await set_tenant_context(db, context.tenant_id)
    return await PricingEngineService.calculate_pricing(
        db, context.tenant_id, payload, persist_snapshot=False
    )


@router.post(
    "/snapshots",
    response_model=PricingPreviewResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_pricing_snapshots(
    payload: PricingPreviewRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CREATE.value)
    ),
) -> PricingPreviewResponse:
    await set_tenant_context(db, context.tenant_id)
    return await PricingEngineService.calculate_pricing(
        db,
        context.tenant_id,
        payload,
        persist_snapshot=True,
        user_id=context.user.id,
    )


@router.get("/snapshots/{snapshot_id}", response_model=ServicePricingSnapshotResponse)
async def get_pricing_snapshot(
    snapshot_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> ServicePricingSnapshotResponse:
    await set_tenant_context(db, context.tenant_id)
    snap = await PricingEngineService.get_snapshot(db, context.tenant_id, snapshot_id)
    return ServicePricingSnapshotResponse.model_validate(snap)


@router.get("/billable-items", response_model=BillableItemListResponse)
async def list_billable_items(
    customer_id: uuid.UUID | None = Query(default=None),
    inward_entry_id: uuid.UUID | None = Query(default=None),
    include_retests: bool = Query(default=False),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> BillableItemListResponse:
    await set_tenant_context(db, context.tenant_id)
    return await PricingEngineService.list_billable_items(
        db,
        context.tenant_id,
        customer_id=customer_id,
        inward_entry_id=inward_entry_id,
        include_retests=include_retests,
    )
