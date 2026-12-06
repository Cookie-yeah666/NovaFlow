from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.finance.models import (
    AccountCreate,
    BudgetAllocationUpdate,
    BudgetCreate,
    CategoryCreate,
    FinanceError,
    PayeeCreate,
    TagCreate,
    TransactionCreate,
    TransactionSplit,
    to_minor,
)


def test_to_minor_rounds_plain_decimal_to_cents() -> None:
    assert to_minor("28.50") == 2850
    assert to_minor(Decimal("0.01")) == 1
    assert to_minor(1000) == 100000


@pytest.mark.parametrize("value", ["0", "0.00", "0.001", "", "nan", "Infinity"])
def test_transaction_amount_rejects_zero_or_invalid_values(value: str) -> None:
    with pytest.raises((FinanceError, ValidationError)):
        TransactionCreate(
            budget_id="budget-1",
            account_id="account-1",
            occurred_on="2026-12-05",
            amount=value,
        )


def test_transaction_split_requires_positive_magnitude() -> None:
    with pytest.raises((FinanceError, ValidationError)):
        TransactionSplit(category_id="food", amount="0")


def test_budget_and_account_models_normalize_names_and_currency() -> None:
    budget = BudgetCreate(name="  生活账本  ", currency="cny")
    account = AccountCreate(
        budget_id="budget-1",
        name="  现金  ",
        account_type="cash",
        on_budget=True,
    )
    category = CategoryCreate(budget_id="budget-1", group_id="group-1", name="餐饮")
    payee = PayeeCreate(budget_id="budget-1", name="  食堂 ")
    tag = TagCreate(budget_id="budget-1", name="  日常 ")
    allocation = BudgetAllocationUpdate(
        budget_id="budget-1",
        category_id="food",
        month="2026-12",
        amount="500.00",
    )

    assert budget.name == "生活账本"
    assert budget.currency == "CNY"
    assert account.name == "现金"
    assert category.name == "餐饮"
    assert payee.name == "食堂"
    assert tag.name == "日常"
    assert allocation.amount_minor == 50000


def test_transaction_defaults_keep_decimal_currency_precision() -> None:
    transaction = TransactionCreate(
        budget_id="budget-1",
        account_id="account-1",
        occurred_on="2026-12-05",
        amount="-28.50",
        payee_id="payee-1",
        category_id="food",
        note="午饭",
    )

    assert transaction.amount_minor == -2850
    assert transaction.currency_decimals == 2


def test_transaction_amount_preserves_expense_sign() -> None:
    transaction = TransactionCreate(
        budget_id="budget-1",
        account_id="account-1",
        occurred_on="2026-12-05",
        amount="-0.01",
    )

    assert transaction.amount_minor == -1
