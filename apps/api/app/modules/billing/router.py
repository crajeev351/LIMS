"""Unified Module 9 API Router Aggregation."""

from __future__ import annotations

from fastapi import APIRouter

from app.modules.billing.adjustment_router import adjustment_router
from app.modules.billing.automation_router import automation_router
from app.modules.billing.credit_router import (
    credit_router,
    customer_billing_router,
)
from app.modules.billing.expense_router import expense_router
from app.modules.billing.invoice_router import invoice_router
from app.modules.billing.ledger_router import ledger_router
from app.modules.billing.metadata_router import router as metadata_router
from app.modules.billing.payment_router import payment_router
from app.modules.billing.period_router import period_router
from app.modules.billing.pricing_router import router as pricing_router
from app.modules.billing.quote_proforma_router import quote_proforma_router
from app.modules.billing.reporting_router import reporting_router
from app.modules.billing.tax_router import router as tax_router

router = APIRouter()
router.include_router(metadata_router)
router.include_router(tax_router)
router.include_router(pricing_router)
router.include_router(credit_router)
router.include_router(customer_billing_router)
router.include_router(period_router)
router.include_router(quote_proforma_router)
router.include_router(invoice_router)
router.include_router(payment_router)
router.include_router(ledger_router)
router.include_router(adjustment_router)
router.include_router(expense_router)
router.include_router(reporting_router)
router.include_router(automation_router)

__all__ = ["router"]
