"""Financial Ledger Arithmetic and Derived Payment Status Calculator.

Invariants:
- Strictly Decimal calculations with ROUND_HALF_UP rounding. No floating-point math.
- Derived payment status is always computed dynamically from transactional records, never stored or hand-edited.
- Supports INITIAL_PAYMENT, RENEWAL, PARTIAL_PAYMENT, REFUND, and ADJUSTMENT.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from app.modules.common.enums import PaymentStatus, TransactionType

TWO_PLACES = Decimal("0.01")


@dataclass(frozen=True)
class FinancialLedgerSummary:
    """Consolidated financial summary computed deterministically from transactions."""

    total_billed: Decimal
    total_paid: Decimal
    total_refunded: Decimal
    net_paid: Decimal
    balance_due: Decimal
    derived_payment_status: str
    currency: str = "INR"


def quantize_money(amount: Decimal | int | float | str) -> Decimal:
    """Quantizes an arbitrary numeric value to 2 decimal places using ROUND_HALF_UP."""
    if not isinstance(amount, Decimal):
        amount = Decimal(str(amount))
    return amount.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def compute_derived_payment_status(
    transactions: Sequence[object],
    due_date: datetime | None = None,
    now: datetime | None = None,
    default_commitment: Decimal | None = None,
) -> FinancialLedgerSummary:
    """Computes dynamic payment summary and derived payment status from a sequence of transactions.

    Rules:
    - Billed total is derived from primary commitments: INITIAL_PAYMENT and RENEWAL transactions.
      If no billing transactions exist, `default_commitment` is used (e.g. plan total amount).
    - Paid total sums total_amount of all settled transactions with payment_status == 'PAID'
      for INITIAL_PAYMENT, RENEWAL, PARTIAL_PAYMENT, and positive ADJUSTMENT.
    - Refund total sums REFUND transactions or those with payment_status == 'REFUNDED'.
    - Net paid = Total paid - Total refunded.
    - Balance due = max(Decimal('0.00'), Total billed - Net paid).
    - Status outcomes:
      * 'REFUNDED': If total_refunded >= total_paid and total_paid > 0
      * 'PAID': If net_paid >= total_billed (or total_billed == 0)
      * 'PARTIALLY_PAID': If net_paid > 0 and net_paid < total_billed
      * 'OVERDUE': If net_paid == 0 and due_date is passed (now > due_date) and total_billed > 0
      * 'UNPAID': Otherwise
    """
    total_billed = Decimal("0.00")
    total_paid = Decimal("0.00")
    total_refunded = Decimal("0.00")
    currency = "INR"

    has_billing_tx = False

    for tx in transactions:
        tx_type = getattr(tx, "transaction_type", None)
        tx_status = getattr(tx, "payment_status", None)
        tx_amount = quantize_money(getattr(tx, "total_amount", Decimal("0.00")))
        tx_currency = getattr(tx, "currency", "INR")
        if tx_currency:
            currency = tx_currency

        # Sum billed obligations (INITIAL_PAYMENT and RENEWAL obligations)
        if tx_type in (TransactionType.INITIAL_PAYMENT.value, TransactionType.RENEWAL.value):
            total_billed += tx_amount
            has_billing_tx = True

        # Sum realized inflows
        if tx_status == PaymentStatus.PAID.value:
            if tx_type in (
                TransactionType.INITIAL_PAYMENT.value,
                TransactionType.RENEWAL.value,
                TransactionType.PARTIAL_PAYMENT.value,
                TransactionType.ADJUSTMENT.value,
            ):
                total_paid += tx_amount

        # Sum realized refunds
        if tx_type == TransactionType.REFUND.value or tx_status == PaymentStatus.REFUNDED.value:
            total_refunded += tx_amount

    # If no initial/renewal transaction recorded yet, fall back to default commitment if provided
    if not has_billing_tx and default_commitment is not None:
        total_billed = quantize_money(default_commitment)

    net_paid = max(Decimal("0.00"), total_paid - total_refunded)
    balance_due = max(Decimal("0.00"), total_billed - net_paid)

    current_time = now or datetime.now(UTC)

    # Derive status
    if total_refunded >= total_paid and total_paid > 0:
        derived_status = "Refunded"
    elif total_billed == Decimal("0.00") or net_paid >= total_billed:
        derived_status = "Paid"
    elif net_paid > Decimal("0.00"):
        derived_status = "Partially Paid"
    elif due_date is not None and current_time > due_date and total_billed > 0:
        derived_status = "Overdue"
    else:
        derived_status = "Unpaid"

    return FinancialLedgerSummary(
        total_billed=total_billed,
        total_paid=total_paid,
        total_refunded=total_refunded,
        net_paid=net_paid,
        balance_due=balance_due,
        derived_payment_status=derived_status,
        currency=currency,
    )
