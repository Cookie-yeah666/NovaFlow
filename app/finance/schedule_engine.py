from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any

from app.finance.models import FinanceError


def _as_date(value: date | str) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise FinanceError("日期格式应为 YYYY-MM-DD", code="invalid_date") from exc


def _add_months(value: date, months: int) -> date:
    month_index = value.year * 12 + value.month - 1 + months
    year, zero_based_month = divmod(month_index, 12)
    month = zero_based_month + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def next_occurrence(
    start_on: date | str,
    frequency: dict[str, Any],
    after: date | str,
) -> date | None:
    start = _as_date(start_on)
    threshold = _as_date(after)
    unit = str(frequency.get("unit") or "month")
    interval = max(1, int(frequency.get("interval") or 1))
    end_on_raw = frequency.get("end_on")
    end_on = _as_date(end_on_raw) if end_on_raw else None
    if unit not in {"day", "week", "month", "year"}:
        raise FinanceError(f"不支持的周期单位: {unit}", code="invalid_schedule")
    if start >= threshold:
        candidate = start
    else:
        candidate = start
        if unit == "day":
            periods = max(1, (threshold - start).days // interval)
            candidate = start + timedelta(days=periods * interval)
            while candidate < threshold:
                candidate += timedelta(days=interval)
        elif unit == "week":
            periods = max(1, (threshold - start).days // (7 * interval))
            candidate = start + timedelta(weeks=periods * interval)
            while candidate < threshold:
                candidate += timedelta(weeks=interval)
        elif unit == "year":
            years = max(1, threshold.year - start.year)
            candidate = _add_months(start, years * 12 * interval)
            while candidate < threshold:
                years += interval
                candidate = _add_months(start, years * 12)
        else:
            months = max(
                1,
                (threshold.year - start.year) * 12
                + threshold.month
                - start.month,
            )
            periods = months // interval
            candidate = _add_months(start, periods * interval)
            while candidate < threshold:
                periods += 1
                candidate = _add_months(start, periods * interval)
    if end_on and candidate > end_on:
        return None
    return candidate
