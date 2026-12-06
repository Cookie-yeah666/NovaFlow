from __future__ import annotations

import sqlite3
from pathlib import Path

from app.finance.migration import migrate_legacy_finance


def _seed_legacy(path: Path) -> None:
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
                    "家教",
                    "2026-12-01T10:00:00+00:00",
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
                (
                    "legacy-other-user",
                    "student-b",
                    "2026-12-02",
                    "expense",
                    1000,
                    "交通",
                    "",
                    "2026-12-02T05:00:00+00:00",
                ),
            ],
        )
        db.execute(
            "INSERT INTO life_budgets(owner_id, monthly_limit_cents, updated_at) "
            "VALUES('student-a', 80000, '2026-12-02T00:00:00+00:00')"
        )


def _state(path: Path, owner_id: str = "student-a") -> dict:
    with sqlite3.connect(path) as db:
        db.row_factory = sqlite3.Row
        transactions = [
            dict(row)
            for row in db.execute(
                "SELECT occurred_on, amount_minor, note "
                "FROM finance_transactions WHERE owner_id = ? "
                "ORDER BY occurred_on, id",
                (owner_id,),
            ).fetchall()
        ]
        budget = db.execute(
            """
            SELECT a.amount_minor
            FROM finance_budget_allocations a
            WHERE a.owner_id = ? AND a.month = '2026-12'
            ORDER BY a.amount_minor DESC
            LIMIT 1
            """,
            (owner_id,),
        ).fetchone()
        legacy_count = db.execute(
            "SELECT COUNT(*) FROM life_transactions WHERE owner_id = ?",
            (owner_id,),
        ).fetchone()[0]
    return {
        "transactions": transactions,
        "transaction_count": len(transactions),
        "budget_minor": budget[0] if budget else None,
        "legacy_count": legacy_count,
    }


def test_migration_preserves_amounts_categories_and_date(tmp_path) -> None:
    path = tmp_path / "life.db"
    _seed_legacy(path)

    result = migrate_legacy_finance(
        store=None,
        db_path=path,
        owner_id="student-a",
        backup_path=tmp_path / "life-backup.db",
    )
    data = _state(path)

    assert result.inserted_transactions == 2
    assert [(row["occurred_on"], row["amount_minor"]) for row in data["transactions"]] == [
        ("2026-12-01", 100000),
        ("2026-12-02", -2850),
    ]
    assert [row["note"] for row in data["transactions"]] == ["家教", "午饭"]
    assert data["budget_minor"] == 80000
    assert data["legacy_count"] == 2
    assert (tmp_path / "life-backup.db").exists()


def test_migration_second_run_is_idempotent(tmp_path) -> None:
    path = tmp_path / "life.db"
    _seed_legacy(path)

    first = migrate_legacy_finance(db_path=path, owner_id="student-a")
    second = migrate_legacy_finance(db_path=path, owner_id="student-a")

    assert first.inserted_transactions == 2
    assert second.inserted_transactions == 0
    assert second.already_migrated is True
    assert _state(path)["transaction_count"] == 2


def test_migration_keeps_owner_isolation(tmp_path) -> None:
    path = tmp_path / "life.db"
    _seed_legacy(path)

    migrate_legacy_finance(db_path=path, owner_id="student-a")

    assert _state(path, "student-b")["transaction_count"] == 0


def test_migration_rolls_back_if_reconciliation_fails(monkeypatch, tmp_path) -> None:
    path = tmp_path / "life.db"
    _seed_legacy(path)

    def fail(*_args, **_kwargs):
        raise RuntimeError("reconciliation failed")

    monkeypatch.setattr("app.finance.migration._reconcile", fail)

    try:
        migrate_legacy_finance(db_path=path, owner_id="student-a")
    except RuntimeError:
        pass

    assert _state(path)["transaction_count"] == 0
