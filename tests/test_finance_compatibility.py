from __future__ import annotations

import sqlite3
from pathlib import Path

from app.auth.models import AuthUser
from app.finance.service import FinanceService
from app.finance.store import FinanceStore
from app.finance.models import (
    AccountCreate,
    BudgetCreate,
    CategoryCreate,
    PayeeCreate,
    TransactionCreate,
)
from app.life.service import LifeService


def _user(user_id: str = "student-a") -> AuthUser:
    return AuthUser(user_id=user_id, username=user_id, role="student")


def _seed(path: Path) -> None:
    with sqlite3.connect(path) as db:
        db.executescript(
            """
            CREATE TABLE life_transactions (
                id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL,
                occurred_on TEXT NOT NULL,
                kind TEXT NOT NULL,
                amount_cents INTEGER NOT NULL,
                category TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE life_budgets (
                owner_id TEXT PRIMARY KEY,
                monthly_limit_cents INTEGER NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        db.executemany(
            """
            INSERT INTO life_transactions(
                id, owner_id, occurred_on, kind, amount_cents, category, note, created_at
            ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "legacy-income",
                    "student-a",
                    "2026-12-01",
                    "income",
                    100000,
                    "兼职",
                    "",
                    "2026-12-01T09:00:00+00:00",
                ),
                (
                    "legacy-lunch",
                    "student-a",
                    "2026-12-02",
                    "expense",
                    2850,
                    "餐饮",
                    "午饭",
                    "2026-12-02T04:00:00+00:00",
                ),
            ],
        )
        db.execute(
            "INSERT INTO life_budgets(owner_id, monthly_limit_cents, updated_at) "
            "VALUES('student-a', 80000, '2026-12-02T00:00:00+00:00')"
        )


def _service(path: Path) -> FinanceService:
    _seed(path)
    return FinanceService(FinanceStore(path), legacy_db_path=path)


def test_legacy_finance_matches_income_expense_and_category_total(tmp_path) -> None:
    service = _service(tmp_path / "life.db")

    payload = service.legacy_finance(_user(), "2026-12")

    assert payload["income"] == 1000.0
    assert payload["expense"] == 28.5
    assert payload["balance"] == 971.5
    assert payload["category_totals"] == [{"category": "餐饮", "amount": 28.5}]
    assert [(item["occurred_on"], item["amount"]) for item in payload["items"]] == [
        ("2026-12-02", 28.5),
        ("2026-12-01", 1000.0),
    ]


def test_life_overview_uses_injected_finance_service(tmp_path) -> None:
    path = tmp_path / "life.db"
    finance = _service(path)
    life = LifeService(path, finance_service=finance)

    data = life.overview(_user())

    assert data["balance"] == 971.5
    assert data["income"] == 1000.0
    assert data["expense"] == 28.5


def test_finance_overview_returns_budget_remaining(tmp_path) -> None:
    service = _service(tmp_path / "life.db")

    overview = service.overview(_user(), "2026-12")

    assert overview["budget_minor"] == 80000
    assert overview["budget_remaining_minor"] == 77150
    assert overview["transaction_count"] == 2


def test_finance_overview_by_budget_does_not_mix_other_budgets(tmp_path) -> None:
    service = FinanceService(FinanceStore(tmp_path / "finance.db"))
    user = _user()
    first = service.create_budget(user, BudgetCreate(name="第一账本"))
    second = service.create_budget(user, BudgetCreate(name="第二账本"))
    first_account = service.create_account(
        user,
        AccountCreate(budget_id=first["id"], name="第一现金"),
    )
    second_account = service.create_account(
        user,
        AccountCreate(budget_id=second["id"], name="第二现金"),
    )
    service.create_transaction(
        user,
        TransactionCreate(
            budget_id=first["id"],
            account_id=first_account["id"],
            occurred_on="2026-12-05",
            amount="-10.00",
        ),
    )
    service.create_transaction(
        user,
        TransactionCreate(
            budget_id=second["id"],
            account_id=second_account["id"],
            occurred_on="2026-12-05",
            amount="-99.00",
        ),
    )

    overview = service.overview(user, "2026-12", budget_id=first["id"])

    assert overview["expense"] == 10.0
    assert overview["transaction_count"] == 1
