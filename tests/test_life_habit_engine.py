from __future__ import annotations

from datetime import date, datetime, timedelta
from math import pow, sqrt

import pytest

from app.life.habit_engine import (
    ENTRY_SKIP,
    ENTRY_UNKNOWN,
    ENTRY_YES,
    HabitFrequency,
    compute_numerical_strength,
    compute_strength,
    compute_streak,
    entry_next_value,
    period_bounds,
)


def test_frequency_normalizes_daily_and_rejects_invalid() -> None:
    daily = HabitFrequency(3, 3)
    assert (daily.numerator, daily.denominator) == (1, 1)
    weekly = HabitFrequency(3, 7)
    assert weekly.as_ratio == pytest.approx(3 / 7)
    with pytest.raises(ValueError):
        HabitFrequency(0, 7)
    with pytest.raises(ValueError):
        HabitFrequency(2, 0)
    with pytest.raises(ValueError):
        HabitFrequency(8, 7)


def test_entry_toggle_cycles_through_yes_skip_and_unknown() -> None:
    assert entry_next_value(ENTRY_YES, skip_enabled=True, unknown_enabled=True) == ENTRY_SKIP
    assert entry_next_value(ENTRY_SKIP, skip_enabled=True, unknown_enabled=True) == 0
    assert entry_next_value(0, skip_enabled=True, unknown_enabled=True) == ENTRY_UNKNOWN
    assert entry_next_value(ENTRY_UNKNOWN, skip_enabled=True, unknown_enabled=True) == ENTRY_YES
    assert entry_next_value(ENTRY_YES, skip_enabled=False, unknown_enabled=False) == 0
    assert entry_next_value(1, skip_enabled=True, unknown_enabled=False) == ENTRY_YES


def test_streak_accepts_today_or_yesterday_but_not_older() -> None:
    today = date(2026, 12, 4)
    assert compute_streak(
        [today - timedelta(days=2), today - timedelta(days=1), today],
        today,
    ) == 3
    assert compute_streak([today - timedelta(days=2), today - timedelta(days=1)], today) == 2
    assert compute_streak([today - timedelta(days=2)], today) == 0


def test_strength_decays_by_frequency_and_skip_keeps_previous_value() -> None:
    frequency = HabitFrequency(1, 1)
    multiplier = pow(0.5, sqrt(1.0) / 13.0)
    values = [ENTRY_YES, 0, ENTRY_YES]
    score = 0.0
    for value in values:
        completion = 1.0 if value > 0 else 0.0
        score = score * multiplier + completion * (1 - multiplier)
    assert compute_strength(values, frequency) == pytest.approx(score)
    before_skip = compute_strength(values, frequency)
    assert compute_strength([*values, ENTRY_SKIP], frequency) == pytest.approx(before_skip)


def test_period_bounds_use_day_week_and_month() -> None:
    daily = period_bounds(date(2026, 12, 4), HabitFrequency(1, 1), first_weekday=0)
    assert daily == (date(2026, 12, 4), date(2026, 12, 4))

    weekly = period_bounds(date(2026, 12, 4), HabitFrequency(3, 7), first_weekday=0)
    assert weekly == (date(2026, 11, 30), date(2026, 12, 6))

    monthly = period_bounds(date(2026, 12, 4), HabitFrequency(8, 30), first_weekday=0)
    assert monthly == (date(2026, 12, 1), date(2026, 12, 31))


def test_period_bounds_never_depend_on_current_clock() -> None:
    fixed = datetime(2020, 1, 1, 12, 0)
    start, end = period_bounds(fixed.date(), HabitFrequency(1, 7), first_weekday=0)
    assert start <= fixed.date() <= end


def test_numerical_strength_respects_at_least_and_at_most_targets() -> None:
    frequency = HabitFrequency(1, 1)
    below = compute_numerical_strength(
        [5000],
        frequency,
        target_value=10,
        target_type="at_least",
    )
    reached = compute_numerical_strength(
        [10000],
        frequency,
        target_value=10,
        target_type="at_least",
    )
    assert reached > below

    within_limit = compute_numerical_strength(
        [1000],
        frequency,
        target_value=2,
        target_type="at_most",
    )
    over_limit = compute_numerical_strength(
        [3000],
        frequency,
        target_value=2,
        target_type="at_most",
    )
    assert within_limit > over_limit
