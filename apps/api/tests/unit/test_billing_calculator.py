"""Unit Tests for Financial Ledger Arithmetic and Derived Payment Status Calculations."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.modules.common.enums import PaymentStatus, TransactionType
from app.modules.subscriptions.billing_calculator import (
    compute_derived_payment_status,
    quantize_money,
)


@dataclass
class MockTransaction:
    transaction_type: str
    total_amount: Decimal
    payment_status: str
    currency: str = "INR"


def test_quantize_money_rounding() -> None:
    """Proves deterministic 2-decimal HALF_UP rounding without floating artifacts."""
    assert quantize_money("100.455") == Decimal("100.46")
    assert quantize_money("100.454") == Decimal("100.45")
    assert quantize_money(100) == Decimal("100.00")
    assert quantize_money(Decimal("123.4")) == Decimal("123.40")


def test_full_payment_derived_status() -> None:
    """Verifies that when net paid equals total billed, status is Paid with zero balance."""
    txs = [
        MockTransaction(
            transaction_type=TransactionType.INITIAL_PAYMENT.value,
            total_amount=Decimal("11798.82"),
            payment_status=PaymentStatus.PAID.value,
        ),
    ]
    summary = compute_derived_payment_status(txs)
    assert summary.total_billed == Decimal("11798.82")
    assert summary.total_paid == Decimal("11798.82")
    assert summary.net_paid == Decimal("11798.82")
    assert summary.balance_due == Decimal("0.00")
    assert summary.derived_payment_status == "Paid"


def test_partial_payment_derived_status() -> None:
    """Verifies that when net paid is between 0 and total billed, status is Partially Paid."""
    txs = [
        MockTransaction(
            transaction_type=TransactionType.INITIAL_PAYMENT.value,
            total_amount=Decimal("10000.00"),
            payment_status=PaymentStatus.PENDING.value,
        ),
        MockTransaction(
            transaction_type=TransactionType.PARTIAL_PAYMENT.value,
            total_amount=Decimal("4000.00"),
            payment_status=PaymentStatus.PAID.value,
        ),
    ]
    summary = compute_derived_payment_status(txs)
    assert summary.total_billed == Decimal("10000.00")
    assert summary.total_paid == Decimal("4000.00")
    assert summary.net_paid == Decimal("4000.00")
    assert summary.balance_due == Decimal("6000.00")
    assert summary.derived_payment_status == "Partially Paid"


def test_unpaid_and_overdue_derived_status() -> None:
    """Verifies transition from Unpaid to Overdue when due date expires without realization."""
    now = datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC)
    future_due = now + timedelta(days=7)
    past_due = now - timedelta(days=2)

    txs = [
        MockTransaction(
            transaction_type=TransactionType.INITIAL_PAYMENT.value,
            total_amount=Decimal("5000.00"),
            payment_status=PaymentStatus.PENDING.value,
        ),
    ]

    # Before deadline: Unpaid
    summary_before = compute_derived_payment_status(txs, due_date=future_due, now=now)
    assert summary_before.derived_payment_status == "Unpaid"
    assert summary_before.balance_due == Decimal("5000.00")

    # After deadline: Overdue
    summary_after = compute_derived_payment_status(txs, due_date=past_due, now=now)
    assert summary_after.derived_payment_status == "Overdue"
    assert summary_after.balance_due == Decimal("5000.00")


def test_refund_derived_status() -> None:
    """Verifies that full refund sets status to Refunded."""
    txs = [
        MockTransaction(
            transaction_type=TransactionType.INITIAL_PAYMENT.value,
            total_amount=Decimal("10000.00"),
            payment_status=PaymentStatus.PAID.value,
        ),
        MockTransaction(
            transaction_type=TransactionType.REFUND.value,
            total_amount=Decimal("10000.00"),
            payment_status=PaymentStatus.REFUNDED.value,
        ),
    ]
    summary = compute_derived_payment_status(txs)
    assert summary.total_paid == Decimal("10000.00")
    assert summary.total_refunded == Decimal("10000.00")
    assert summary.net_paid == Decimal("0.00")
    assert summary.balance_due == Decimal("10000.00")
    assert summary.derived_payment_status == "Refunded"


def test_multi_transaction_ledger_balance() -> None:
    """Simulates multi-transaction history: Initial + Renewal + Partial + Adjustments."""
    txs = [
        MockTransaction(
            transaction_type=TransactionType.INITIAL_PAYMENT.value,
            total_amount=Decimal("10000.00"),
            payment_status=PaymentStatus.PAID.value,
        ),
        MockTransaction(
            transaction_type=TransactionType.RENEWAL.value,
            total_amount=Decimal("12000.00"),
            payment_status=PaymentStatus.PENDING.value,
        ),
        MockTransaction(
            transaction_type=TransactionType.PARTIAL_PAYMENT.value,
            total_amount=Decimal("6000.00"),
            payment_status=PaymentStatus.PAID.value,
        ),
    ]
    summary = compute_derived_payment_status(txs)
    # Total billed = 10000 + 12000 = 22000
    assert summary.total_billed == Decimal("22000.00")
    # Total paid = 10000 + 6000 = 16000
    assert summary.total_paid == Decimal("16000.00")
    # Balance due = 22000 - 16000 = 6000
    assert summary.balance_due == Decimal("6000.00")
    assert summary.derived_payment_status == "Partially Paid"
