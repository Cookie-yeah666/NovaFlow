from __future__ import annotations

from pathlib import Path

from app.auth.models import AuthUser
from app.finance.backup import create_finance_backup, finance_csv, restore_finance_backup
from app.finance.models import (
    AccountCreate,
    BudgetCreate,
    CategoryCreate,
    TagCreate,
    TransactionCreate,
    TransactionSplit,
)
from app.finance.service import FinanceService
from app.finance.store import FinanceStore


def _user() -> AuthUser:
    return AuthUser(
        user_id="student-backup",
        username="student-backup",
        name="student-backup",
        role="student",
        anonymous=False,
    )


def _fixture(path: Path) -> tuple[FinanceService, dict[str, str]]:
    service = FinanceService(FinanceStore(path))
    user = _user()
    budget = service.create_budget(user, BudgetCreate(name="备份账本"))
    account = service.create_account(
        user,
        AccountCreate(budget_id=budget["id"], name="现金"),
    )
    group = service.create_category_group(
        user,
        {"budget_id": budget["id"], "name": "日常", "kind": "expense"},
    )
    food = service.create_category(
        user,
        CategoryCreate(
            budget_id=budget["id"],
            group_id=group["id"],
            name="餐饮",
        ),
    )
    transport = service.create_category(
        user,
        CategoryCreate(
            budget_id=budget["id"],
            group_id=group["id"],
            name="交通",
        ),
    )
    tag = service.create_tag(
        user,
        TagCreate(budget_id=budget["id"], name="工作日"),
    )
    service.create_transaction(
        user,
        TransactionCreate(
            budget_id=budget["id"],
            account_id=account["id"],
            occurred_on="2026-12-05",
            amount="-100.00",
            tag_ids=[tag["id"]],
            splits=[
                TransactionSplit(category_id=food["id"], amount="-70.00"),
                TransactionSplit(category_id=transport["id"], amount="-30.00"),
            ],
        ),
    )
    with service.store.transaction() as db:
        db.execute(
            """
            INSERT INTO finance_budget_allocations(
                id, owner_id, budget_id, category_id, month, amount_minor,
                created_at, updated_at
            ) VALUES('allocation-1', ?, ?, ?, '2026-12', 50000, 'now', 'now')
            """,
            (user.user_id, budget["id"], food["id"]),
        )
    return service, {"budget": budget["id"]}


def test_backup_restore_round_trip_preserves_split_tags_and_budget(tmp_path) -> None:
    source, _scope = _fixture(tmp_path / "source.db")
    backup = create_finance_backup(source.store, _user().user_id)
    target = FinanceService(FinanceStore(tmp_path / "target.db"))

    restored = restore_finance_backup(
        target.store,
        _user().user_id,
        backup,
    )

    assert restored["transactions"] == 1
    assert restored["splits"] == 2
    assert restored["tags"] == 1
    with target.store.transaction() as db:
        assert db.execute(
            "SELECT amount_minor FROM finance_budget_allocations"
        ).fetchone()[0] == 50000


def test_csv_export_neutralizes_formula_prefix() -> None:
    output = finance_csv([{"payee": '=HYPERLINK("x")', "amount": "-1.00"}])
    assert "'=HYPERLINK" in output
    assert "'-1.00" in output


def test_restore_rejects_unknown_backup_version(tmp_path) -> None:
    service = FinanceService(FinanceStore(tmp_path / "target.db"))
    try:
        restore_finance_backup(
            service.store,
            _user().user_id,
            {"format": "novaflow-finance", "version": 999, "tables": {}},
        )
    except ValueError as exc:
        assert "版本" in str(exc)
    else:
        raise AssertionError("unsupported backup version should fail")
