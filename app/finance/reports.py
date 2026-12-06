from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from typing import Any, Iterable


@dataclass(frozen=True)
class TimePoint:
    date: date
    balance_minor: int


@dataclass(frozen=True)
class CashFlowPoint:
    period: str
    income_minor: int
    expense_minor: int

    @property
    def net_minor(self) -> int:
        return self.income_minor - self.expense_minor


@dataclass(frozen=True)
class BreakdownRow:
    key: str
    amount_minor: int


def _as_date(value: date | str) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def _month_end(value: date) -> date:
    return value.replace(day=calendar.monthrange(value.year, value.month)[1])


def _next_month(value: date) -> date:
    if value.month == 12:
        return date(value.year + 1, 1, 1)
    return date(value.year, value.month + 1, 1)


def report_cash_flow(
    transactions: Iterable[dict[str, Any]],
    start_on: date | str,
    end_on: date | str,
    interval: str = "month",
) -> list[CashFlowPoint]:
    if interval != "month":
        raise ValueError("当前仅支持按月现金流")
    start = _as_date(start_on)
    end = _as_date(end_on)
    buckets: dict[str, list[int]] = {}
    cursor = start.replace(day=1)
    while cursor <= end:
        buckets[cursor.strftime("%Y-%m")] = [0, 0]
        cursor = _next_month(cursor)
    for transaction in transactions:
        occurred = _as_date(transaction["occurred_on"])
        if occurred < start or occurred > end or transaction.get("transfer_group_id"):
            continue
        amount = int(transaction["amount_minor"])
        bucket = buckets.setdefault(occurred.strftime("%Y-%m"), [0, 0])
        if amount > 0:
            bucket[0] += amount
        else:
            bucket[1] += -amount
    return [
        CashFlowPoint(period=period, income_minor=values[0], expense_minor=values[1])
        for period, values in sorted(buckets.items())
    ]


def report_spending(
    transactions: Iterable[dict[str, Any]],
    filters: dict[str, Any],
    group_by: str = "category",
) -> list[BreakdownRow]:
    start_raw = filters.get("start_on")
    end_raw = filters.get("end_on")
    start = _as_date(start_raw) if start_raw else None
    end = _as_date(end_raw) if end_raw else None
    totals: dict[str, int] = {}
    for transaction in transactions:
        if transaction.get("transfer_group_id"):
            continue
        occurred = _as_date(transaction["occurred_on"])
        if start and occurred < start or end and occurred > end:
            continue
        amount = int(transaction["amount_minor"])
        if amount >= 0:
            continue
        key = str(transaction.get(group_by) or "未分类")
        totals[key] = totals.get(key, 0) + (-amount)
    return [
        BreakdownRow(key=key, amount_minor=value)
        for key, value in sorted(totals.items(), key=lambda item: (-item[1], item[0]))
    ]


def report_net_worth(
    transactions: Iterable[dict[str, Any]],
    accounts: Iterable[dict[str, Any]],
    end_on: date | str,
) -> list[TimePoint]:
    end = _as_date(end_on)
    account_list = list(accounts)
    opening = sum(int(account.get("opening_minor", 0)) for account in account_list)
    entries = [
        (_as_date(transaction["occurred_on"]), int(transaction["amount_minor"]))
        for transaction in transactions
        if not transaction.get("transfer_group_id")
    ]
    if not entries:
        return [TimePoint(date=end, balance_minor=opening)]
    first = min(value[0] for value in entries)
    points: list[TimePoint] = []
    cursor = first.replace(day=1)
    balance = opening
    while cursor <= end:
        period_end = min(_month_end(cursor), end)
        balance += sum(amount for occurred, amount in entries if cursor <= occurred <= period_end)
        points.append(TimePoint(date=period_end, balance_minor=balance))
        cursor = _next_month(cursor)
    return points
