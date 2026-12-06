from __future__ import annotations

import pytest

from app.finance.models import FinanceError
from app.finance.transaction_engine import validate_splits


def test_split_total_must_equal_parent_amount() -> None:
    with pytest.raises(FinanceError, match="拆分金额"):
        validate_splits(-10000, [-3000, -6999])


def test_split_total_accepts_exact_balanced_parent() -> None:
    validate_splits(-10000, [-3000, -7000])


def test_split_total_rejects_zero_lines() -> None:
    with pytest.raises(FinanceError):
        validate_splits(100, [0, 100])
