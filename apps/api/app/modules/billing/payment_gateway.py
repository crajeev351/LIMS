"""Payment Gateway Adapter Interface & Deterministic HMAC Mock Adapter (L9.8)."""

from __future__ import annotations

import hashlib
import hmac
from abc import ABC, abstractmethod


class PaymentGatewayAdapter(ABC):
    """Pluggable gateway interface; production implementations plug in per provider_code."""

    @abstractmethod
    def verify_webhook_signature(
        self,
        *,
        raw_body: bytes,
        provided_signature: str,
        webhook_secret: str,
    ) -> bool:
        """Verify inbound webhook cryptographic HMAC signature."""


class MockPaymentGatewayAdapter(PaymentGatewayAdapter):
    """HMAC-SHA256 webhook verification stub requiring real secret matching (zero network I/O)."""

    @staticmethod
    def sign_payload(raw_body: bytes, webhook_secret: str) -> str:
        return hmac.new(
            webhook_secret.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).hexdigest()

    def verify_webhook_signature(
        self,
        *,
        raw_body: bytes,
        provided_signature: str,
        webhook_secret: str,
    ) -> bool:
        expected = self.sign_payload(raw_body, webhook_secret)
        cleaned = provided_signature.strip()
        if cleaned.lower().startswith("sha256="):
            cleaned = cleaned[7:]
        return hmac.compare_digest(expected.lower(), cleaned.lower())
