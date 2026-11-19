import secrets
import uuid
from decimal import Decimal
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.common.enums import (
    PaymentMethod,
    PaymentStatus,
    TransactionType,
)
from app.modules.platform.models import AuditLog
from app.modules.subscriptions.models import SubscriptionTransaction


@pytest.mark.asyncio
async def test_payment_verify_and_unverify_toggle(
    subscription_test_fixture: dict[str, Any],
) -> None:
    """Tests toggling a payment transaction between verified (PAID) and unverified (PENDING)."""
    fixture = subscription_test_fixture
    sub = fixture["subscription"]
    lab = fixture["laboratory"]
    admin = fixture["admin"]
    super_token = fixture["super_token"]
    factory = get_session_factory()

    ref = f"UTR-TOGGLE-{secrets.token_hex(4).upper()}"
    tx_id = uuid.uuid4()

    async with factory() as session:
        await set_super_admin_context(session, True)

        tx = SubscriptionTransaction(
            id=tx_id,
            subscription_id=sub.id,
            laboratory_id=lab.id,
            transaction_type=TransactionType.INITIAL_PAYMENT.value,
            amount=Decimal("10000.00"),
            tax_amount=Decimal("1800.00"),
            discount_amount=Decimal("0.00"),
            total_amount=Decimal("11800.00"),
            currency="INR",
            payment_status=PaymentStatus.PENDING.value,
            payment_method=PaymentMethod.BANK_TRANSFER.value,
            payment_reference=ref,
            recorded_by_admin_id=admin.id,
        )
        session.add(tx)
        await session.commit()

    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        headers = {"Authorization": f"Bearer {super_token}"}

        # 1. Verify Payment (Click 1) -> Status becomes PAID
        verify_resp = await ac.post(
            f"/api/v1/super-admin/payments/{tx_id}/verify",
            headers=headers,
            json={"notes": "Click 1 - Verify payment", "send_receipt_email": False},
        )
        assert verify_resp.status_code == 200, verify_resp.text
        assert verify_resp.json()["payment_status"] == "PAID"

        # Verify audit trail for verification
        async with factory() as session:
            await set_super_admin_context(session, True)
            audit = (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.action == "PAYMENT_VERIFIED",
                        AuditLog.entity_id == str(tx_id),
                    )
                )
            ).scalar_one_or_none()
            assert audit is not None

        # 2. Unverify Payment (Click 2) -> Status switches back to PENDING
        unverify_resp = await ac.post(
            f"/api/v1/super-admin/payments/{tx_id}/unverify",
            headers=headers,
            json={"notes": "Click 2 - Revert to unverified"},
        )
        assert unverify_resp.status_code == 200, unverify_resp.text
        assert unverify_resp.json()["payment_status"] == "PENDING"

        # Verify audit trail for unverification
        async with factory() as session:
            await set_super_admin_context(session, True)
            audit_unverify = (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.action == "PAYMENT_UNVERIFIED",
                        AuditLog.entity_id == str(tx_id),
                    )
                )
            ).scalar_one_or_none()
            assert audit_unverify is not None

        # 3. Verify Payment Again (Click 3) -> Status becomes PAID again
        verify_again_resp = await ac.post(
            f"/api/v1/super-admin/payments/{tx_id}/verify",
            headers=headers,
            json={"send_receipt_email": False},
        )
        assert verify_again_resp.status_code == 200, verify_again_resp.text
        assert verify_again_resp.json()["payment_status"] == "PAID"
