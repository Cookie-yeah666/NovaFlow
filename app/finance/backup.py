from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from typing import Any, Iterable

from app.finance.store import FinanceStore


BACKUP_FORMAT = "novaflow-finance"
BACKUP_VERSION = 1

OWNER_TABLES = (
    "finance_budgets",
    "finance_account_groups",
    "finance_accounts",
    "finance_category_groups",
    "finance_categories",
    "finance_payees",
    "finance_tags",
    "finance_transactions",
    "finance_transaction_splits",
    "finance_transaction_tags",
    "finance_budget_allocations",
    "finance_budget_carryovers",
    "finance_rules",
    "finance_schedules",
    "finance_import_sessions",
    "finance_import_mappings",
    "finance_reports",
    "finance_preferences",
    "finance_sync_conflicts",
)

RESTORE_DELETE_ORDER = (
    "finance_sync_conflicts",
    "finance_preferences",
    "finance_reports",
    "finance_import_mappings",
    "finance_import_sessions",
    "finance_schedules",
    "finance_rules",
    "finance_budget_carryovers",
    "finance_budget_allocations",
    "finance_transaction_tags",
    "finance_transaction_splits",
    "finance_transactions",
    "finance_tags",
    "finance_payees",
    "finance_categories",
    "finance_category_groups",
    "finance_accounts",
    "finance_account_groups",
    "finance_budgets",
)

RESTORE_INSERT_ORDER = (
    "finance_budgets",
    "finance_account_groups",
    "finance_accounts",
    "finance_category_groups",
    "finance_categories",
    "finance_payees",
    "finance_tags",
    "finance_transactions",
    "finance_transaction_splits",
    "finance_transaction_tags",
    "finance_budget_allocations",
    "finance_budget_carryovers",
    "finance_rules",
    "finance_schedules",
    "finance_import_sessions",
    "finance_import_mappings",
    "finance_reports",
    "finance_preferences",
    "finance_sync_conflicts",
)


def create_finance_backup(store: FinanceStore, owner_id: str) -> dict[str, Any]:
    store.initialize()
    tables: dict[str, list[dict[str, Any]]] = {}
    with store.transaction() as db:
        for table in OWNER_TABLES:
            rows = db.execute(
                f"SELECT * FROM {table} WHERE owner_id = ?",
                (owner_id,),
            ).fetchall()
            tables[table] = [dict(row) for row in rows]
    return {
        "format": BACKUP_FORMAT,
        "version": BACKUP_VERSION,
        "owner_id": owner_id,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tables": tables,
    }


def _table_columns(db: Any, table: str) -> set[str]:
    return {
        row["name"]
        for row in db.execute(f"PRAGMA table_info({table})").fetchall()
    }


def restore_finance_backup(
    store: FinanceStore,
    owner_id: str,
    backup: dict[str, Any],
) -> dict[str, int]:
    if backup.get("format") != BACKUP_FORMAT:
        raise ValueError("不支持的财务备份格式")
    if int(backup.get("version") or 0) != BACKUP_VERSION:
        raise ValueError("不支持的财务备份版本")
    tables = backup.get("tables")
    if not isinstance(tables, dict):
        raise ValueError("财务备份缺少数据表")
    store.initialize()
    counts: dict[str, int] = {}
    with store.transaction() as db:
        db.execute("PRAGMA defer_foreign_keys=ON")
        for table in RESTORE_DELETE_ORDER:
            db.execute(f"DELETE FROM {table} WHERE owner_id = ?", (owner_id,))
        for table in RESTORE_INSERT_ORDER:
            columns = _table_columns(db, table)
            rows = tables.get(table) or []
            accepted = 0
            for raw in rows:
                if not isinstance(raw, dict):
                    continue
                row = {
                    key: value
                    for key, value in raw.items()
                    if key in columns and key != "owner_id"
                }
                row["owner_id"] = owner_id
                if not row:
                    continue
                names = list(row)
                placeholders = ",".join("?" for _ in names)
                db.execute(
                    f"INSERT INTO {table}({','.join(names)}) VALUES({placeholders})",
                    tuple(row[name] for name in names),
                )
                accepted += 1
            counts[table] = accepted
    return {
        "budgets": counts.get("finance_budgets", 0),
        "accounts": counts.get("finance_accounts", 0),
        "transactions": counts.get("finance_transactions", 0),
        "splits": counts.get("finance_transaction_splits", 0),
        "tags": counts.get("finance_tags", 0),
    }


def _safe_csv_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@")):
        return f"'{text}"
    return text


def finance_csv(rows: Iterable[dict[str, Any]]) -> str:
    materialized = list(rows)
    fields: list[str] = []
    for row in materialized:
        for key in row:
            if key not in fields:
                fields.append(str(key))
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields or ["id"], extrasaction="ignore")
    writer.writeheader()
    for row in materialized:
        writer.writerow(
            {field: _safe_csv_cell(row.get(field)) for field in fields}
        )
    return "\ufeff" + output.getvalue()
