"""Deterministic Date Calculation Engine for Subscriptions and Renewals.

Strict Invariants:
- All datetime values stored and returned are timezone-aware UTC.
- Month-based arithmetic uses dateutil.relativedelta for standard calendar month preservation.
- Leap day rules: Feb 29 + 1 year resolves cleanly to Feb 28.
- Month-end rules: Jan 31 + 1 month resolves to Feb 28 (or Feb 29 in leap years), Aug 31 + 1 month resolves to Sep 30.
- Active renewal extends validity strictly from the current `end_date`.
- Expired renewal establishes new validity starting from the `effective_date`.
"""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta

from app.modules.common.enums import SubscriptionStatus

IST_TIMEZONE = ZoneInfo("Asia/Kolkata")


def to_utc(dt: datetime) -> datetime:
    """Ensures datetime is timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def format_datetime_ist(dt: datetime | None, fmt: str = "%d %b %Y, %I:%M %p IST") -> str:
    """Formats a UTC datetime in Indian Standard Time (IST) for display in receipts and UI."""
    if dt is None:
        return "N/A"
    utc_dt = to_utc(dt)
    ist_dt = utc_dt.astimezone(IST_TIMEZONE)
    return ist_dt.strftime(fmt)


def add_duration_to_datetime(
    base_dt: datetime,
    duration_months: int | None = None,
    custom_days: int | None = None,
) -> datetime:
    """Adds purchased duration (months or custom days) to a base UTC datetime.

    Uses `relativedelta` for month arithmetic to correctly handle variable-length
    months and leap years.
    """
    base_utc = to_utc(base_dt)

    if duration_months is not None and duration_months > 0:
        return base_utc + relativedelta(months=duration_months)
    elif custom_days is not None and custom_days > 0:
        return base_utc + timedelta(days=custom_days)
    else:
        raise ValueError("Either duration_months (> 0) or custom_days (> 0) must be specified.")


def calculate_renewal_dates(
    current_status: str,
    current_start_date: datetime | None,
    current_end_date: datetime | None,
    duration_months: int | None = None,
    custom_days: int | None = None,
    effective_date: datetime | None = None,
) -> tuple[datetime, datetime, bool]:
    """Computes exact start_date and end_date for a subscription renewal.

    Rules:
    1. If subscription is ACTIVE and current_end_date is in the future relative to effective_date:
       - new_start_date = current_start_date (preserves historical start date)
       - new_end_date = current_end_date + purchased_duration
       - was_reactivated = False
    2. If subscription is EXPIRED (or current_end_date <= effective_date, or start_date is None):
       - new_start_date = effective_date
       - new_end_date = effective_date + purchased_duration
       - was_reactivated = True

    Returns:
        tuple[datetime, datetime, bool]: (new_start_date, new_end_date, was_reactivated)
    """
    now_utc = to_utc(effective_date or datetime.now(UTC))

    is_currently_active = (
        current_status == SubscriptionStatus.ACTIVE.value
        and current_end_date is not None
        and to_utc(current_end_date) > now_utc
    )

    if is_currently_active and current_end_date is not None:
        # Active subscription extension: append duration to existing end_date
        new_start_date = to_utc(current_start_date) if current_start_date else now_utc
        new_end_date = add_duration_to_datetime(
            base_dt=current_end_date,
            duration_months=duration_months,
            custom_days=custom_days,
        )
        was_reactivated = False
    else:
        # Expired or un-started subscription: reset start_date to effective_date
        new_start_date = now_utc
        new_end_date = add_duration_to_datetime(
            base_dt=now_utc,
            duration_months=duration_months,
            custom_days=custom_days,
        )
        was_reactivated = True

    return new_start_date, new_end_date, was_reactivated
