from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


FINANCE_SCHEMA_VERSION = 1

FINANCE_SCHEMA = """
CREATE TABLE IF NOT EXISTS finance_schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS finance_budgets (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    name TEXT NOT NULL,
    budget_type TEXT NOT NULL DEFAULT 'envelope'
        CHECK (budget_type IN ('envelope', 'tracking')),
    currency TEXT NOT NULL DEFAULT 'CNY',
    currency_decimals INTEGER NOT NULL DEFAULT 2,
    month_start_day INTEGER NOT NULL DEFAULT 1
        CHECK (month_start_day BETWEEN 1 AND 28),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    deleted_at TEXT
);

CREATE INDEX IF NOT EXISTS ix_finance_budgets_owner
    ON finance_budgets(owner_id, deleted_at);

CREATE TABLE IF NOT EXISTS finance_account_groups (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    budget_id TEXT NOT NULL REFERENCES finance_budgets(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    hidden INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    deleted_at TEXT
);

CREATE INDEX IF NOT EXISTS ix_finance_account_groups_owner_budget
    ON finance_account_groups(owner_id, budget_id, deleted_at);

CREATE TABLE IF NOT EXISTS finance_accounts (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    budget_id TEXT NOT NULL REFERENCES finance_budgets(id) ON DELETE CASCADE,
    group_id TEXT REFERENCES finance_account_groups(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    account_type TEXT NOT NULL DEFAULT 'cash',
    on_budget INTEGER NOT NULL DEFAULT 1,
    closed INTEGER NOT NULL DEFAULT 0,
    opening_minor INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT '',
    bank_provider TEXT NOT NULL DEFAULT '',
    bank_external_id TEXT NOT NULL DEFAULT '',
    last_reconciled_on TEXT,
    last_reconciled_minor INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    deleted_at TEXT
);

CREATE INDEX IF NOT EXISTS ix_finance_accounts_owner_budget
    ON finance_accounts(owner_id, budget_id, closed, deleted_at);

CREATE TABLE IF NOT EXISTS finance_category_groups (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    budget_id TEXT NOT NULL REFERENCES finance_budgets(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'expense'
        CHECK (kind IN ('income', 'expense', 'credit')),
    position INTEGER NOT NULL DEFAULT 0,
    hidden INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    deleted_at TEXT
);

CREATE INDEX IF NOT EXISTS ix_finance_category_groups_owner_budget
    ON finance_category_groups(owner_id, budget_id, deleted_at);

CREATE TABLE IF NOT EXISTS finance_categories (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    budget_id TEXT NOT NULL REFERENCES finance_budgets(id) ON DELETE CASCADE,
    group_id TEXT NOT NULL REFERENCES finance_category_groups(id) ON DELETE RESTRICT,
    name TEXT NOT NULL,
    hidden INTEGER NOT NULL DEFAULT 0,
    rollover INTEGER NOT NULL DEFAULT 1,
    note TEXT NOT NULL DEFAULT '',
    position INTEGER NOT NULL DEFAULT 0,
    goal_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    deleted_at TEXT
);

CREATE INDEX IF NOT EXISTS ix_finance_categories_owner_budget
    ON finance_categories(owner_id, budget_id, group_id, deleted_at);

CREATE TABLE IF NOT EXISTS finance_payees (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    budget_id TEXT NOT NULL REFERENCES finance_budgets(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    deleted_at TEXT
);

CREATE INDEX IF NOT EXISTS ix_finance_payees_owner_budget
    ON finance_payees(owner_id, budget_id, deleted_at);

CREATE TABLE IF NOT EXISTS finance_tags (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    budget_id TEXT NOT NULL REFERENCES finance_budgets(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    color TEXT NOT NULL DEFAULT '#6D8B74',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    deleted_at TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_finance_tags_owner_budget_name
    ON finance_tags(owner_id, budget_id, name)
    WHERE deleted_at IS NULL;

CREATE TABLE IF NOT EXISTS finance_transactions (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    budget_id TEXT NOT NULL REFERENCES finance_budgets(id) ON DELETE CASCADE,
    account_id TEXT NOT NULL REFERENCES finance_accounts(id) ON DELETE RESTRICT,
    occurred_on TEXT NOT NULL,
    amount_minor INTEGER NOT NULL CHECK (amount_minor != 0),
    currency_decimals INTEGER NOT NULL DEFAULT 2,
    payee_id TEXT REFERENCES finance_payees(id) ON DELETE SET NULL,
    imported_payee TEXT NOT NULL DEFAULT '',
    category_id TEXT REFERENCES finance_categories(id) ON DELETE SET NULL,
    note TEXT NOT NULL DEFAULT '',
    cleared INTEGER NOT NULL DEFAULT 0,
    reconciled INTEGER NOT NULL DEFAULT 0,
    parent_id TEXT REFERENCES finance_transactions(id) ON DELETE CASCADE,
    transfer_group_id TEXT,
    transfer_peer_id TEXT REFERENCES finance_transactions(id) ON DELETE SET NULL,
    schedule_id TEXT,
    imported_id TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    deleted_at TEXT,
    CHECK (parent_id IS NULL OR transfer_group_id IS NULL)
);

CREATE INDEX IF NOT EXISTS ix_finance_transactions_owner_budget_date
    ON finance_transactions(owner_id, budget_id, occurred_on DESC, deleted_at);
CREATE INDEX IF NOT EXISTS ix_finance_transactions_account
    ON finance_transactions(owner_id, account_id, occurred_on DESC);
CREATE INDEX IF NOT EXISTS ix_finance_transactions_imported
    ON finance_transactions(owner_id, account_id, imported_id);
CREATE INDEX IF NOT EXISTS ix_finance_transactions_transfer
    ON finance_transactions(owner_id, transfer_group_id);

CREATE TABLE IF NOT EXISTS finance_transaction_splits (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    transaction_id TEXT NOT NULL REFERENCES finance_transactions(id) ON DELETE CASCADE,
    category_id TEXT REFERENCES finance_categories(id) ON DELETE SET NULL,
    amount_minor INTEGER NOT NULL CHECK (amount_minor != 0),
    note TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_finance_splits_transaction
    ON finance_transaction_splits(owner_id, transaction_id);

CREATE TABLE IF NOT EXISTS finance_transaction_tags (
    owner_id TEXT NOT NULL,
    transaction_id TEXT NOT NULL REFERENCES finance_transactions(id) ON DELETE CASCADE,
    tag_id TEXT NOT NULL REFERENCES finance_tags(id) ON DELETE CASCADE,
    PRIMARY KEY (transaction_id, tag_id)
);

CREATE TABLE IF NOT EXISTS finance_budget_allocations (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    budget_id TEXT NOT NULL REFERENCES finance_budgets(id) ON DELETE CASCADE,
    category_id TEXT NOT NULL REFERENCES finance_categories(id) ON DELETE CASCADE,
    month TEXT NOT NULL,
    amount_minor INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_finance_budget_allocations
    ON finance_budget_allocations(owner_id, budget_id, category_id, month);

CREATE TABLE IF NOT EXISTS finance_budget_carryovers (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    budget_id TEXT NOT NULL REFERENCES finance_budgets(id) ON DELETE CASCADE,
    category_id TEXT NOT NULL REFERENCES finance_categories(id) ON DELETE CASCADE,
    month TEXT NOT NULL,
    amount_minor INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'automatic',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_finance_budget_carryovers
    ON finance_budget_carryovers(owner_id, budget_id, category_id, month);

CREATE TABLE IF NOT EXISTS finance_rules (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    budget_id TEXT NOT NULL REFERENCES finance_budgets(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    match_mode TEXT NOT NULL DEFAULT 'all'
        CHECK (match_mode IN ('all', 'any')),
    conditions_json TEXT NOT NULL DEFAULT '[]',
    actions_json TEXT NOT NULL DEFAULT '[]',
    position INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    deleted_at TEXT
);

CREATE TABLE IF NOT EXISTS finance_schedules (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    budget_id TEXT NOT NULL REFERENCES finance_budgets(id) ON DELETE CASCADE,
    account_id TEXT NOT NULL REFERENCES finance_accounts(id) ON DELETE RESTRICT,
    name TEXT NOT NULL,
    next_on TEXT NOT NULL,
    frequency_json TEXT NOT NULL DEFAULT '{}',
    template_json TEXT NOT NULL DEFAULT '{}',
    amount_minor INTEGER,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    deleted_at TEXT
);

CREATE TABLE IF NOT EXISTS finance_import_sessions (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    budget_id TEXT NOT NULL REFERENCES finance_budgets(id) ON DELETE CASCADE,
    account_id TEXT NOT NULL REFERENCES finance_accounts(id) ON DELETE CASCADE,
    format TEXT NOT NULL,
    filename TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'preview',
    mapping_json TEXT NOT NULL DEFAULT '{}',
    preview_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS finance_import_mappings (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    session_id TEXT NOT NULL REFERENCES finance_import_sessions(id) ON DELETE CASCADE,
    transaction_id TEXT REFERENCES finance_transactions(id) ON DELETE SET NULL,
    external_id TEXT NOT NULL DEFAULT '',
    fingerprint TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_finance_import_fingerprint
    ON finance_import_mappings(owner_id, session_id, fingerprint);

CREATE TABLE IF NOT EXISTS finance_reports (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    budget_id TEXT NOT NULL REFERENCES finance_budgets(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    report_type TEXT NOT NULL,
    config_json TEXT NOT NULL DEFAULT '{}',
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    deleted_at TEXT
);

CREATE TABLE IF NOT EXISTS finance_preferences (
    owner_id TEXT PRIMARY KEY,
    default_budget_id TEXT,
    experimental_enabled INTEGER NOT NULL DEFAULT 0,
    theme TEXT NOT NULL DEFAULT 'system',
    density TEXT NOT NULL DEFAULT 'comfortable',
    date_format TEXT NOT NULL DEFAULT 'YYYY-MM-DD',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS finance_bank_connections (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    budget_id TEXT NOT NULL REFERENCES finance_budgets(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    account_id TEXT REFERENCES finance_accounts(id) ON DELETE SET NULL,
    external_account_id TEXT NOT NULL DEFAULT '',
    credential_ref TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'not_configured',
    settings_json TEXT NOT NULL DEFAULT '{}',
    last_synced_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS finance_migration_map (
    owner_id TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    legacy_id TEXT NOT NULL,
    finance_id TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    migrated_at TEXT NOT NULL,
    PRIMARY KEY (owner_id, entity_type, legacy_id)
);

CREATE TABLE IF NOT EXISTS finance_sync_conflicts (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    budget_id TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    local_json TEXT NOT NULL,
    remote_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE INDEX IF NOT EXISTS ix_finance_sync_conflicts_owner
    ON finance_sync_conflicts(owner_id, status, created_at DESC);
"""


class FinanceStore:
    """Owns the SQLite lifecycle for NovaFlow's native finance domain."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.db_path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=5000")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def initialize(self) -> None:
        with self.transaction() as db:
            db.executescript(FINANCE_SCHEMA)
            db.execute(
                """
                INSERT INTO finance_schema_meta(key, value)
                VALUES('schema_version', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (str(FINANCE_SCHEMA_VERSION),),
            )

    def table_names(self) -> set[str]:
        with self.transaction() as db:
            return {
                row["name"]
                for row in db.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type = 'table' AND name LIKE 'finance_%'"
                ).fetchall()
            }

    def schema_version(self) -> int:
        with self.transaction() as db:
            row = db.execute(
                "SELECT value FROM finance_schema_meta WHERE key = 'schema_version'"
            ).fetchone()
        return int(row["value"]) if row else 0
