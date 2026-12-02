"""Unified Module 9 API Router Aggregation."""

from __future__ import annotations

from fastapi import APIRouter

from app.modules.billing.metadata_router import router as metadata_router
from app.modules.billing.pricing_router import router as pricing_router
from app.modules.billing.tax_router import router as tax_router

router = APIRouter()
router.include_router(metadata_router)
router.include_router(pricing_router)
router.include_router(tax_router)

__all__ = ["router"]
