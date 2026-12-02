"""FastAPI HTTP Router for Module 9 Part L9.2 — Tax/GST Engine, HSN/SAC, GSTIN & Rounding."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_db_session
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.billing.tax_schemas import (
    GstinValidateRequest,
    GstinValidateResponse,
    GstinValidationRuleResponse,
    GstinValidationRuleUpsertRequest,
    HsnSacCreateRequest,
    HsnSacResponse,
    HsnSacUpdateRequest,
    RoundingRuleResponse,
    RoundingRuleUpsertRequest,
    TaxAuditLogItem,
    TaxCalculationRequest,
    TaxCalculationResponse,
    TaxConfigurationCloneVersionRequest,
    TaxConfigurationCreateRequest,
    TaxConfigurationResponse,
    TaxConfigurationUpdateRequest,
    TaxConfigurationValidateActivateRequest,
    TaxRuleInput,
    TaxRuleResponse,
    TaxRuleUpdateRequest,
)
from app.modules.billing.tax_service import TaxEngineService
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

router = APIRouter(prefix="/billing/tax", tags=["Billing Tax & GST Engine"])


@router.get("/configurations", response_model=list[TaxConfigurationResponse])
async def list_tax_configurations(
    is_active: bool | None = Query(default=None),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[TaxConfigurationResponse]:
    await set_tenant_context(db, context.tenant_id)
    rows = await TaxEngineService.list_tax_configurations(
        db, context.tenant_id, is_active=is_active
    )
    return [TaxConfigurationResponse.model_validate(r) for r in rows]


@router.post(
    "/configurations",
    response_model=TaxConfigurationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_tax_configuration(
    payload: TaxConfigurationCreateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> TaxConfigurationResponse:
    await set_tenant_context(db, context.tenant_id)
    cfg = await TaxEngineService.create_tax_configuration(
        db, context.tenant_id, context.user.id, payload
    )
    return TaxConfigurationResponse.model_validate(cfg)


@router.get("/configurations/{config_id}", response_model=TaxConfigurationResponse)
async def get_tax_configuration(
    config_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> TaxConfigurationResponse:
    await set_tenant_context(db, context.tenant_id)
    cfg = await TaxEngineService.get_tax_configuration(db, context.tenant_id, config_id)
    return TaxConfigurationResponse.model_validate(cfg)


@router.patch("/configurations/{config_id}", response_model=TaxConfigurationResponse)
async def update_tax_configuration(
    config_id: uuid.UUID,
    payload: TaxConfigurationUpdateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> TaxConfigurationResponse:
    await set_tenant_context(db, context.tenant_id)
    cfg = await TaxEngineService.update_tax_configuration(
        db, context.tenant_id, context.user.id, config_id, payload
    )
    return TaxConfigurationResponse.model_validate(cfg)


@router.post("/configurations/{config_id}/activate", response_model=TaxConfigurationResponse)
async def validate_and_activate_tax_configuration(
    config_id: uuid.UUID,
    payload: TaxConfigurationValidateActivateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> TaxConfigurationResponse:
    await set_tenant_context(db, context.tenant_id)
    cfg = await TaxEngineService.validate_and_activate_tax_configuration(
        db, context.tenant_id, context.user.id, config_id, payload
    )
    return TaxConfigurationResponse.model_validate(cfg)


@router.post("/configurations/{config_id}/deactivate", response_model=TaxConfigurationResponse)
async def deactivate_tax_configuration(
    config_id: uuid.UUID,
    reason: str | None = Query(default=None),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> TaxConfigurationResponse:
    await set_tenant_context(db, context.tenant_id)
    cfg = await TaxEngineService.deactivate_tax_configuration(
        db, context.tenant_id, context.user.id, config_id, reason=reason
    )
    return TaxConfigurationResponse.model_validate(cfg)


@router.post(
    "/configurations/{config_id}/versions",
    response_model=TaxConfigurationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def clone_tax_configuration_version(
    config_id: uuid.UUID,
    payload: TaxConfigurationCloneVersionRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> TaxConfigurationResponse:
    await set_tenant_context(db, context.tenant_id)
    cfg = await TaxEngineService.clone_tax_configuration_version(
        db, context.tenant_id, context.user.id, config_id, payload
    )
    return TaxConfigurationResponse.model_validate(cfg)


@router.get("/configurations/{config_id}/history", response_model=list[TaxAuditLogItem])
async def get_tax_configuration_history(
    config_id: uuid.UUID,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[TaxAuditLogItem]:
    await set_tenant_context(db, context.tenant_id)
    logs = await TaxEngineService.list_tax_history(db, context.tenant_id, config_id)
    return [TaxAuditLogItem.model_validate(item) for item in logs]


@router.post(
    "/configurations/{config_id}/rules",
    response_model=TaxRuleResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_tax_rule(
    config_id: uuid.UUID,
    payload: TaxRuleInput,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> TaxRuleResponse:
    await set_tenant_context(db, context.tenant_id)
    rule = await TaxEngineService.add_tax_rule(
        db, context.tenant_id, context.user.id, config_id, payload
    )
    return TaxRuleResponse.model_validate(rule)


@router.patch("/rules/{rule_id}", response_model=TaxRuleResponse)
async def update_tax_rule(
    rule_id: uuid.UUID,
    payload: TaxRuleUpdateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> TaxRuleResponse:
    await set_tenant_context(db, context.tenant_id)
    rule = await TaxEngineService.update_tax_rule(
        db, context.tenant_id, context.user.id, rule_id, payload
    )
    return TaxRuleResponse.model_validate(rule)


@router.get("/hsn-sac", response_model=list[HsnSacResponse])
async def list_hsn_sac(
    is_active: bool | None = Query(default=None),
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[HsnSacResponse]:
    await set_tenant_context(db, context.tenant_id)
    rows = await TaxEngineService.list_hsn_sac(db, context.tenant_id, is_active=is_active)
    return [HsnSacResponse.model_validate(r) for r in rows]


@router.post("/hsn-sac", response_model=HsnSacResponse, status_code=status.HTTP_201_CREATED)
async def create_hsn_sac(
    payload: HsnSacCreateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> HsnSacResponse:
    await set_tenant_context(db, context.tenant_id)
    row = await TaxEngineService.create_hsn_sac(db, context.tenant_id, context.user.id, payload)
    return HsnSacResponse.model_validate(row)


@router.patch("/hsn-sac/{hsn_id}", response_model=HsnSacResponse)
async def update_hsn_sac(
    hsn_id: uuid.UUID,
    payload: HsnSacUpdateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> HsnSacResponse:
    await set_tenant_context(db, context.tenant_id)
    row = await TaxEngineService.update_hsn_sac(
        db, context.tenant_id, context.user.id, hsn_id, payload
    )
    return HsnSacResponse.model_validate(row)


@router.get("/gstin-rules", response_model=list[GstinValidationRuleResponse])
async def list_gstin_rules(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[GstinValidationRuleResponse]:
    await set_tenant_context(db, context.tenant_id)
    rows = await TaxEngineService.list_gstin_rules(db, context.tenant_id)
    return [GstinValidationRuleResponse.model_validate(r) for r in rows]


@router.put("/gstin-rules", response_model=GstinValidationRuleResponse)
async def upsert_gstin_rule(
    payload: GstinValidationRuleUpsertRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> GstinValidationRuleResponse:
    await set_tenant_context(db, context.tenant_id)
    row = await TaxEngineService.upsert_gstin_rule(db, context.tenant_id, context.user.id, payload)
    return GstinValidationRuleResponse.model_validate(row)


@router.post("/validate-gstin", response_model=GstinValidateResponse)
async def validate_gstin(
    payload: GstinValidateRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> GstinValidateResponse:
    await set_tenant_context(db, context.tenant_id)
    return await TaxEngineService.validate_gstin(
        db,
        context.tenant_id,
        payload.gstin,
        country_code=payload.country_code,
    )


@router.get("/rounding-rules", response_model=list[RoundingRuleResponse])
async def list_rounding_rules(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> list[RoundingRuleResponse]:
    await set_tenant_context(db, context.tenant_id)
    rows = await TaxEngineService.list_rounding_rules(db, context.tenant_id)
    return [RoundingRuleResponse.model_validate(r) for r in rows]


@router.put("/rounding-rules", response_model=RoundingRuleResponse)
async def upsert_rounding_rule(
    payload: RoundingRuleUpsertRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value)
    ),
) -> RoundingRuleResponse:
    await set_tenant_context(db, context.tenant_id)
    row = await TaxEngineService.upsert_rounding_rule(
        db, context.tenant_id, context.user.id, payload
    )
    return RoundingRuleResponse.model_validate(row)


@router.post("/calculate", response_model=TaxCalculationResponse)
async def calculate_tax_preview(
    payload: TaxCalculationRequest,
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> TaxCalculationResponse:
    await set_tenant_context(db, context.tenant_id)
    return await TaxEngineService.calculate_tax(db, context.tenant_id, payload)
