from __future__ import annotations

from app.finance.budget_engine import (
    apply_credit_carryover,
    compute_envelope_month,
    compute_tracking_month,
)


def test_envelope_available_combines_carryover_budget_and_activity() -> None:
    assert compute_envelope_month(50000, -12500, 7500) == 45000


def test_envelope_adjustment_can_move_money_between_categories() -> None:
    assert compute_envelope_month(50000, -12500, 7500, -5000) == 40000


def test_envelope_activity_must_be_signed() -> None:
    assert compute_envelope_month(10000, 2500, 0) == 12500


def test_tracking_difference_is_plan_minus_actual() -> None:
    assert compute_tracking_month(50000, 42000) == 8000
    assert compute_tracking_month(50000, 65000) == -15000


def test_credit_carryover_never_returns_negative_payment_requirement() -> None:
    assert apply_credit_carryover(12500, 5000) == 0


def test_credit_carryover_returns_unpaid_budgeted_payment() -> None:
    assert apply_credit_carryover(5000, 12500) == 7500
