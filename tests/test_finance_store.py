from __future__ import annotations

import sqlite3

import pytest

from app.finance.store import FinanceStore


EXPECTED_TABLES = {
    "finance_account_groups",
    "finance_accounts",
    "finance_bank_connections",
    "finance_budget_allocations",
    "finance_budget_carryovers",
    "finance_budgets",
    "finance_categories",
    "finance_category_groups",
    "finance_import_mappings",
    "finance_import_sessions",
    "finance_migration_map",
    "finance_payees",
    "finance_preferences",
    "finance_reports",
    "finance_rules",
    "finance_schedules",
    "finance_sync_conflicts",
    "finance_tags",
    "finance_transaction_splits",
    "finance_transaction_tags",
    "finance_transactions",
}


def test_store_creates_finance_tables_alongside_existing_life_data(tmp_path) -> None:
    path = tmp_path / "life.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE life_transactions(id TEXT PRIMARY KEY)")
        db.execute("INSERT INTO life_transactions(id) VALUES('legacy-1')")

    store = FinanceStore(path)
    store.initialize()

    assert EXPECTED_TABLES <= store.table_names()
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT id FROM life_transactions").fetchone()[0] == "legacy-1"


def test_store_sets_finance_schema_version(tmp_path) -> None:
    store = FinanceStore(tmp_path / "life.db")
    store.initialize()

    assert store.schema_version() == 1


def test_initialize_is_idempotent(tmp_path) -> None:
    store = FinanceStore(tmp_path / "life.db")
    store.initialize()
    store.initialize()

    assert store.schema_version() == 1


def test_transaction_context_rolls_back_on_error(tmp_path) -> None:
    store = FinanceStore(tmp_path / "life.db")
    store.initialize()

    with pytest.raises(RuntimeError):
        with store.transaction() as db:
            db.execute(
                """
                INSERT INTO finance_budgets(
                    id, owner_id, name, budget_type, currency, created_at, updated_at
                ) VALUES('budget-1', 'student-a', '生活账本', 'envelope', 'CNY', 'now', 'now')
                """
            )
            raise RuntimeError("rollback")

    with store.transaction() as db:
        assert db.execute("SELECT COUNT(*) FROM finance_budgets").fetchone()[0] == 0


def test_foreign_keys_are_enabled(tmp_path) -> None:
    store = FinanceStore(tmp_path / "life.db")
    store.initialize()

    with store.transaction() as db:
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
