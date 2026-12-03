"""FastAPI Metadata Endpoints for Module 9 (Zero Hardcoded UI Lists)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_current_tenant_id, get_db_session
from app.infrastructure.db.rls import set_tenant_context
from app.modules.access_control.dependencies import require_permission
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.billing.metadata_schemas import BillingMetadataOptionsResponse
from app.modules.billing.metadata_service import get_billing_metadata_options
from app.modules.billing.seed_service import load_policies_and_labels_catalogue
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.users.dependencies import (
    AuthenticatedContext,
    get_current_authenticated_context,
)

router = APIRouter(prefix="/billing/metadata", tags=["Billing Metadata"])


@router.get("/options", response_model=BillingMetadataOptionsResponse)
async def fetch_billing_metadata_options(
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db_session),
) -> BillingMetadataOptionsResponse:
    """Return all dynamic billing/ledger/tax workflow options, labels, and flags."""
    await set_tenant_context(db, tenant_id)
    return await get_billing_metadata_options(db=db, tenant_id=tenant_id)


@router.get("/mobile-policy")
async def fetch_mobile_billing_policy(
    context: AuthenticatedContext = Depends(get_current_authenticated_context),
    db: AsyncSession = Depends(get_db_session),
    _perm: Any = Depends(
        require_permission(PermissionModule.BILLING.value, PermissionAction.VIEW.value)
    ),
) -> dict[str, Any]:
    """Return tenant-configurable Mobile Billing permissions & web-only handoff policy."""
    await set_tenant_context(db, context.tenant_id)
    catalogue = await load_policies_and_labels_catalogue()
    policy: dict[str, Any] = dict(catalogue.get("default_mobile_billing_policy", {}))
    settings = await db.scalar(
        select(LaboratoryOperationalSettings).where(
            LaboratoryOperationalSettings.tenant_id == context.tenant_id
        )
    )
    if settings and isinstance(settings.custom_settings, dict):
        override = settings.custom_settings.get("mobile_billing_policy")
        if isinstance(override, dict):
            policy.update(override)
    return policy
