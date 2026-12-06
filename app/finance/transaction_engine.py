from __future__ import annotations

from collections.abc import Sequence

from app.finance.models import FinanceError


def validate_splits(total_minor: int, splits: Sequence[int]) -> None:
    """Ensure split lines are non-zero and add up exactly to the parent."""
    values = [int(value) for value in splits]
    if any(value == 0 for value in values):
        raise FinanceError("拆分金额不能为 0", code="invalid_split_amount", status_code=422)
    if sum(values) != int(total_minor):
        raise FinanceError(
            "拆分金额之和必须等于交易金额",
            code="invalid_split_total",
            status_code=422,
        )
