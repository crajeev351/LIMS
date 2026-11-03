"""Unit Tests for Subscription Date Calculations, Month-Ends, Leap Years, and Timezones."""

from datetime import UTC, datetime

import pytest

from app.modules.common.enums import SubscriptionStatus
from app.modules.subscriptions.date_calculator import (
    add_duration_to_datetime,
    calculate_renewal_dates,
    format_datetime_ist,
    to_utc,
)


@pytest.mark.parametrize(
    ("base_dt", "months", "expected_dt"),
    [
        # Standard 1 month addition
        (
            datetime(2026, 1, 15, 12, 0, 0, tzinfo=UTC),
            1,
            datetime(2026, 2, 15, 12, 0, 0, tzinfo=UTC),
        ),
        # Month-end Jan 31 -> Feb 28 in non-leap year (2025)
        (
            datetime(2025, 1, 31, 10, 0, 0, tzinfo=UTC),
            1,
            datetime(2025, 2, 28, 10, 0, 0, tzinfo=UTC),
        ),
        # Month-end Jan 31 -> Feb 29 in leap year (2024)
        (
            datetime(2024, 1, 31, 10, 0, 0, tzinfo=UTC),
            1,
            datetime(2024, 2, 29, 10, 0, 0, tzinfo=UTC),
        ),
        # Leap day Feb 29, 2024 + 12 months (1 year) -> Feb 28, 2025
        (
            datetime(2024, 2, 29, 14, 30, 0, tzinfo=UTC),
            12,
            datetime(2025, 2, 28, 14, 30, 0, tzinfo=UTC),
        ),
        # Month-end Aug 31 -> Sep 30 (30-day month)
        (
            datetime(2026, 8, 31, 9, 15, 0, tzinfo=UTC),
            1,
            datetime(2026, 9, 30, 9, 15, 0, tzinfo=UTC),
        ),
        # Multi-month: Oct 31 + 4 months -> Feb 28 (non-leap 2027)
        (
            datetime(2026, 10, 31, 0, 0, 0, tzinfo=UTC),
            4,
            datetime(2027, 2, 28, 0, 0, 0, tzinfo=UTC),
        ),
        # 24 Months commitment
        (
            datetime(2026, 3, 1, 0, 0, 0, tzinfo=UTC),
            24,
            datetime(2028, 3, 1, 0, 0, 0, tzinfo=UTC),
        ),
    ],
)
def test_month_based_duration_additions(
    base_dt: datetime, months: int, expected_dt: datetime
) -> None:
    """Verifies standard enterprise calendar month-end clipping and leap year handling."""
    res = add_duration_to_datetime(base_dt=base_dt, duration_months=months)
    assert res == expected_dt


def test_custom_days_duration_addition() -> None:
    """Verifies custom duration in days arithmetic."""
    base = datetime(2026, 5, 1, 10, 0, 0, tzinfo=UTC)
    res = add_duration_to_datetime(base_dt=base, custom_days=45)
    assert res == datetime(2026, 6, 15, 10, 0, 0, tzinfo=UTC)


def test_invalid_duration_parameters_raise_error() -> None:
    """Verifies ValueError when neither months nor days are provided."""
    base = datetime.now(UTC)
    with pytest.raises(ValueError, match="Either duration_months"):
        add_duration_to_datetime(base_dt=base)


def test_active_subscription_renewal_extends_from_existing_expiry() -> None:
    """Active subscription renewal preserves start_date and appends duration to end_date."""
    orig_start = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    orig_end = datetime(2026, 12, 31, 23, 59, 59, tzinfo=UTC)
    now = datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC)

    new_start, new_end, reactivated = calculate_renewal_dates(
        current_status=SubscriptionStatus.ACTIVE.value,
        current_start_date=orig_start,
        current_end_date=orig_end,
        duration_months=12,
        effective_date=now,
    )

    assert new_start == orig_start
    assert new_end == datetime(2027, 12, 31, 23, 59, 59, tzinfo=UTC)
    assert reactivated is False


def test_expired_subscription_renewal_starts_from_effective_date() -> None:
    """Expired subscription renewal resets start_date to effective_date and extends from it."""
    orig_start = datetime(2025, 1, 1, 0, 0, 0, tzinfo=UTC)
    orig_end = datetime(2025, 12, 31, 23, 59, 59, tzinfo=UTC)
    now = datetime(2026, 4, 15, 10, 0, 0, tzinfo=UTC)

    new_start, new_end, reactivated = calculate_renewal_dates(
        current_status=SubscriptionStatus.EXPIRED.value,
        current_start_date=orig_start,
        current_end_date=orig_end,
        duration_months=6,
        effective_date=now,
    )

    assert new_start == now
    assert new_end == datetime(2026, 10, 15, 10, 0, 0, tzinfo=UTC)
    assert reactivated is True


def test_status_active_but_past_end_date_treated_as_expired() -> None:
    """If DB status is ACTIVE but end_date has already passed, renewal acts as expired."""
    orig_start = datetime(2025, 1, 1, 0, 0, 0, tzinfo=UTC)
    orig_end = datetime(2025, 6, 1, 0, 0, 0, tzinfo=UTC)
    now = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)  # now is past orig_end

    new_start, new_end, reactivated = calculate_renewal_dates(
        current_status=SubscriptionStatus.ACTIVE.value,
        current_start_date=orig_start,
        current_end_date=orig_end,
        duration_months=3,
        effective_date=now,
    )

    assert new_start == now
    assert new_end == datetime(2026, 4, 1, 0, 0, 0, tzinfo=UTC)
    assert reactivated is True


def test_ist_formatting_and_timezone_conversion() -> None:
    """Verifies UTC datetimes are accurately translated to Indian Standard Time (IST)."""
    utc_dt = datetime(2026, 8, 15, 4, 30, 0, tzinfo=UTC)
    # IST is UTC + 5h30m -> 10:00 AM IST
    ist_str = format_datetime_ist(utc_dt)
    assert "15 Aug 2026, 10:00 AM IST" in ist_str

    # Naive datetime is automatically converted to UTC
    naive_dt = datetime(2026, 1, 1, 0, 0, 0)
    utc_converted = to_utc(naive_dt)
    assert utc_converted.tzinfo == UTC
