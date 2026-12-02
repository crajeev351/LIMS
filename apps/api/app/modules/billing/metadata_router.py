"""FastAPI Metadata Endpoints for Module 9 (Zero Hardcoded UI Lists)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.deps import get_current_tenant_id, get_db_session
from app.infrastructure.db.rls import set_tenant_context
from app.modules.billing.metadata_schemas import BillingMetadataOptionsResponse
from app.modules.billing.metadata_service import get_billing_metadata_options

router = APIRouter(prefix="/billing/metadata", tags=["Billing Metadata"])


@router.get("/options", response_model=BillingMetadataOptionsResponse)
async def fetch_billing_metadata_options(
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db_session),
) -> BillingMetadataOptionsResponse:
    """Return all dynamic billing/ledger/tax workflow options, labels, and flags."""
    await set_tenant_context(db, tenant_id)
    return await get_billing_metadata_options(db=db, tenant_id=tenant_id)
