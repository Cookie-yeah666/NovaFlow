"""Pure habit scheduling and scoring rules."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from math import pow, sqrt
from typing import Iterable, Sequence


ENTRY_UNKNOWN = -1
ENTRY_NO = 0
ENTRY_AUTO = 1
ENTRY_YES = 2
ENTRY_SKIP = 3


@dataclass(frozen=True)
class HabitFrequency:
    numerator: int = 1
    denominator: int = 1

    def __post_init__(self) -> None:
        if self.numerator < 1 or self.denominator < 1:
            raise ValueError("frequency values must be positive")
        if self.numerator > self.denominator:
            raise ValueError("frequency cannot exceed one completion per day")
        if self.numerator == self.denominator:
            object.__setattr__(self, "numerator", 1)
            object.__setattr__(self, "denominator", 1)

    @property
    def as_ratio(self) -> float:
        return self.numerator / self.denominator


def entry_next_value(
    value: int,
    *,
    skip_enabled: bool,
    unknown_enabled: bool,
) -> int:
    if value == ENTRY_AUTO:
        return ENTRY_YES
    if value == ENTRY_YES:
        return ENTRY_SKIP if skip_enabled else ENTRY_NO
    if value == ENTRY_SKIP:
        return ENTRY_NO
    if value == ENTRY_NO:
        return ENTRY_UNKNOWN if unknown_enabled else ENTRY_YES
    return ENTRY_YES


def compute_streak(completed_dates: Iterable[date], today: date) -> int:
    dates = sorted(set(completed_dates), reverse=True)
    if not dates:
        return 0
    cursor = today
    if dates[0] != cursor:
        cursor -= timedelta(days=1)
    if dates[0] != cursor:
        return 0
    streak = 0
    for item in dates:
        if item == cursor:
            streak += 1
            cursor -= timedelta(days=1)
        elif item < cursor:
            break
    return streak


def compute_strength(values: Sequence[int], frequency: HabitFrequency) -> float:
    multiplier = pow(0.5, sqrt(frequency.as_ratio) / 13.0)
    score = 0.0
    for value in values:
        if value in (ENTRY_SKIP, ENTRY_UNKNOWN):
            continue
        completion = 1.0 if value > 0 else 0.0
        score = score * multiplier + completion * (1.0 - multiplier)
    return score


def compute_numerical_strength(
    values: Sequence[int],
    frequency: HabitFrequency,
    *,
    target_value: float,
    target_type: str,
) -> float:
    multiplier = pow(0.5, sqrt(frequency.as_ratio) / 13.0)
    daily_target = max(0.0, target_value) / frequency.denominator
    score = 0.0
    for value in values:
        if value in (ENTRY_SKIP, ENTRY_UNKNOWN):
            continue
        actual = max(0.0, value / 1000)
        if daily_target <= 0:
            completion = 1.0 if actual == 0 else 0.0
        elif target_type == "at_most":
            completion = (
                1.0
                if actual <= daily_target
                else max(0.0, 1.0 - (actual - daily_target) / daily_target)
            )
        else:
            completion = min(1.0, actual / daily_target)
        score = score * multiplier + completion * (1.0 - multiplier)
    return score


def period_bounds(
    value: date,
    frequency: HabitFrequency,
    *,
    first_weekday: int = 0,
) -> tuple[date, date]:
    if frequency.denominator <= 1:
        return value, value
    if frequency.denominator <= 7:
        monday_based_days = (value.weekday() - first_weekday) % 7
        start = value - timedelta(days=monday_based_days)
        return start, start + timedelta(days=6)
    start = value.replace(day=1)
    end = value.replace(day=calendar.monthrange(value.year, value.month)[1])
    return start, end
