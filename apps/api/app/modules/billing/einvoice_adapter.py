"""E-Invoicing / IRN Adapter Interface and Test Stub (Module 9 Part L9.2).

No hardcoded IRP HTTP calls are shipped; production providers plug into EInvoiceAdapter.
"""

from __future__ import annotations

import hashlib
import uuid
from abc import ABC, abstractmethod
from datetime import UTC, datetime

from app.modules.billing.tax_schemas import EInvoiceIrnRequest, EInvoiceIrnResponse


class EInvoiceAdapter(ABC):
    """Abstract provider interface for statutory B2B e-Invoice IRN registration."""

    @abstractmethod
    async def generate_irn(
        self,
        *,
        tenant_id: uuid.UUID,
        payload: EInvoiceIrnRequest,
    ) -> EInvoiceIrnResponse:
        """Register an issued tax invoice with the configured IRP provider and return IRN."""

    @abstractmethod
    async def cancel_irn(
        self,
        *,
        tenant_id: uuid.UUID,
        irn: str,
        reason: str,
    ) -> dict[str, str]:
        """Cancel a previously generated IRN within the provider window."""


class MockEInvoiceAdapter(EInvoiceAdapter):
    """Deterministic local/test stub simulating IRN/ACK generation without external network I/O."""

    async def generate_irn(
        self,
        *,
        tenant_id: uuid.UUID,
        payload: EInvoiceIrnRequest,
    ) -> EInvoiceIrnResponse:
        seed_input = (
            f"{tenant_id}|{payload.invoice_id}|{payload.invoice_number}|"
            f"{payload.invoice_date.isoformat()}|{payload.total_invoice_value}"
        )
        irn_hash = hashlib.sha256(seed_input.encode("utf-8")).hexdigest()
        ack_no = str(int(irn_hash[:14], 16))[:15]
        now = datetime.now(UTC)
        qr_payload = hashlib.sha256(f"QR|{irn_hash}".encode()).hexdigest()
        return EInvoiceIrnResponse(
            status="MOCK_REGISTERED",
            irn=irn_hash,
            ack_number=ack_no,
            ack_timestamp=now,
            signed_qr_payload=qr_payload,
        )

    async def cancel_irn(
        self,
        *,
        tenant_id: uuid.UUID,
        irn: str,
        reason: str,
    ) -> dict[str, str]:
        return {
            "status": "MOCK_CANCELLED",
            "tenant_id": str(tenant_id),
            "irn": irn,
            "reason": reason,
        }
