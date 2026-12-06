from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.finance.store import FinanceStore


@dataclass(frozen=True)
class MigrationResult:
    inserted_transactions: int
    migrated_budget: bool
    already_migrated: bool
    pending_transactions: int = 0


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _stable_id(prefix: str, *parts: str) -> str:
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:16]
    return f"{prefix}-{digest}"


def _source_hash(payload: dict) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _backup_database(source: Path, target: Path | None) -> None:
    if target is None or not source.exists():
        return
    if source.resolve() == target.resolve():
        raise ValueError("备份路径不能与原数据库相同")
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        return
    with sqlite3.connect(source) as source_db, sqlite3.connect(target) as target_db:
        source_db.backup(target_db)


def _table_names(db: sqlite3.Connection) -> set[str]:
    return {
        row[0]
        for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }


def _ensure_budget(
    db: sqlite3.Connection,
    owner_id: str,
) -> tuple[str, str, str]:
    budget_id = _stable_id("finance-budget", owner_id)
    account_group_id = _stable_id("finance-account-group", owner_id, "cash")
    account_id = _stable_id("finance-account", owner_id, "cash")
    timestamp = _now()
    db.execute(
        """
        INSERT OR IGNORE INTO finance_budgets(
            id, owner_id, name, budget_type, currency, currency_decimals,
            month_start_day, created_at, updated_at
        ) VALUES(?, ?, '生活账本', 'envelope', 'CNY', 2, 1, ?, ?)
        """,
        (budget_id, owner_id, timestamp, timestamp),
    )
    db.execute(
        """
        INSERT OR IGNORE INTO finance_account_groups(
            id, owner_id, budget_id, name, position, created_at, updated_at
        ) VALUES(?, ?, ?, '现金', 0, ?, ?)
        """,
        (account_group_id, owner_id, budget_id, timestamp, timestamp),
    )
    db.execute(
        """
        INSERT OR IGNORE INTO finance_accounts(
            id, owner_id, budget_id, group_id, name, account_type, on_budget,
            opening_minor, sort_order, created_at, updated_at
        ) VALUES(?, ?, ?, ?, '现金', 'cash', 1, 0, 0, ?, ?)
        """,
        (
            account_id,
            owner_id,
            budget_id,
            account_group_id,
            timestamp,
            timestamp,
        ),
    )
    return budget_id, account_id, account_group_id


def _ensure_category_group(
    db: sqlite3.Connection,
    owner_id: str,
    budget_id: str,
    kind: str,
) -> str:
    label = "收入" if kind == "income" else "支出"
    group_id = _stable_id("finance-category-group", owner_id, kind)
    timestamp = _now()
    db.execute(
        """
        INSERT OR IGNORE INTO finance_category_groups(
            id, owner_id, budget_id, name, kind, position, created_at, updated_at
        ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            group_id,
            owner_id,
            budget_id,
            label,
            kind,
            0 if kind == "expense" else 1,
            timestamp,
            timestamp,
        ),
    )
    return group_id


def _ensure_category(
    db: sqlite3.Connection,
    owner_id: str,
    budget_id: str,
    kind: str,
    name: str,
) -> str:
    group_id = _ensure_category_group(db, owner_id, budget_id, kind)
    category_id = _stable_id("finance-category", owner_id, kind, name)
    timestamp = _now()
    db.execute(
        """
        INSERT OR IGNORE INTO finance_categories(
            id, owner_id, budget_id, group_id, name, created_at, updated_at
        ) VALUES(?, ?, ?, ?, ?, ?, ?)
        """,
        (
            category_id,
            owner_id,
            budget_id,
            group_id,
            name,
            timestamp,
            timestamp,
        ),
    )
    return category_id


def _reconcile(
    db: sqlite3.Connection,
    *,
    owner_id: str,
    expected_count: int,
    expected_sum: int,
) -> None:
    row = db.execute(
        """
        SELECT COUNT(*), COALESCE(SUM(t.amount_minor), 0)
        FROM finance_migration_map m
        JOIN finance_transactions t ON t.id = m.finance_id
        WHERE m.owner_id = ? AND m.entity_type = 'transaction'
          AND t.deleted_at IS NULL
        """,
        (owner_id,),
    ).fetchone()
    if row[0] != expected_count or row[1] != expected_sum:
        raise RuntimeError(
            f"旧账迁移校验失败: expected {expected_count}/{expected_sum}, "
            f"got {row[0]}/{row[1]}"
        )


def migrate_legacy_finance(
    *,
    store: FinanceStore | None = None,
    db_path: Path | None = None,
    owner_id: str,
    backup_path: Path | None = None,
) -> MigrationResult:
    if not owner_id.strip():
        raise ValueError("owner_id 不能为空")
    if store is None and db_path is None:
        raise ValueError("store 或 db_path 必须提供")
    finance_store = store or FinanceStore(Path(db_path))
    path = finance_store.db_path
    _backup_database(path, backup_path)
    finance_store.initialize()

    with finance_store.transaction() as db:
        tables = _table_names(db)
        if "life_transactions" not in tables or "life_budgets" not in tables:
            return MigrationResult(0, False, True, 0)

        legacy_rows = [
            dict(row)
            for row in db.execute(
                "SELECT * FROM life_transactions WHERE owner_id = ? "
                "ORDER BY occurred_on, created_at, id",
                (owner_id,),
            ).fetchall()
        ]
        legacy_budget = db.execute(
            "SELECT monthly_limit_cents FROM life_budgets WHERE owner_id = ?",
            (owner_id,),
        ).fetchone()
        if not legacy_rows and legacy_budget is None:
            return MigrationResult(0, False, True, 0)

        budget_id, account_id, _account_group_id = _ensure_budget(db, owner_id)
        inserted = 0
        pending = 0
        expected_sum = 0
        migrated_budget = False

        for row in legacy_rows:
            legacy_id = str(row["id"])
            existing = db.execute(
                "SELECT finance_id FROM finance_migration_map "
                "WHERE owner_id = ? AND entity_type = 'transaction' AND legacy_id = ?",
                (owner_id, legacy_id),
            ).fetchone()
            if existing:
                migrated = db.execute(
                    "SELECT amount_minor FROM finance_transactions WHERE id = ?",
                    (existing["finance_id"],),
                ).fetchone()
                if migrated:
                    expected_sum += int(migrated["amount_minor"])
                continue

            kind = str(row.get("kind") or "")
            raw_minor = int(row.get("amount_cents") or 0)
            if kind not in {"income", "expense"} or raw_minor <= 0:
                pending += 1
                continue
            amount_minor = raw_minor if kind == "income" else -raw_minor
            category_name = " ".join(str(row.get("category") or "其他").split())[:50]
            category_id = _ensure_category(
                db,
                owner_id,
                budget_id,
                kind,
                category_name or "其他",
            )
            transaction_id = _stable_id(
                "finance-transaction",
                owner_id,
                legacy_id,
            )
            created_at = str(row.get("created_at") or _now())
            occurred_on = str(row.get("occurred_on") or created_at[:10])
            note = " ".join(str(row.get("note") or "").split())[:1000]
            db.execute(
                """
                INSERT INTO finance_transactions(
                    id, owner_id, budget_id, account_id, occurred_on,
                    amount_minor, currency_decimals, category_id, note,
                    cleared, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, 2, ?, ?, 1, ?, ?)
                """,
                (
                    transaction_id,
                    owner_id,
                    budget_id,
                    account_id,
                    occurred_on,
                    amount_minor,
                    category_id,
                    note,
                    created_at,
                    created_at,
                ),
            )
            db.execute(
                """
                INSERT INTO finance_migration_map(
                    owner_id, entity_type, legacy_id, finance_id, source_hash, migrated_at
                ) VALUES(?, 'transaction', ?, ?, ?, ?)
                """,
                (
                    owner_id,
                    legacy_id,
                    transaction_id,
                    _source_hash(row),
                    _now(),
                ),
            )
            inserted += 1
            expected_sum += amount_minor

        if legacy_budget is not None:
            budget_category_id = _ensure_category(
                db,
                owner_id,
                budget_id,
                "expense",
                "未分配",
            )
            month = datetime.now().strftime("%Y-%m")
            amount_minor = int(legacy_budget[0])
            db.execute(
                """
                INSERT INTO finance_budget_allocations(
                    id, owner_id, budget_id, category_id, month,
                    amount_minor, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(owner_id, budget_id, category_id, month) DO UPDATE SET
                    amount_minor = excluded.amount_minor,
                    updated_at = excluded.updated_at
                """,
                (
                    _stable_id("finance-allocation", owner_id, budget_id, month),
                    owner_id,
                    budget_id,
                    budget_category_id,
                    month,
                    amount_minor,
                    _now(),
                    _now(),
                ),
            )
            db.execute(
                """
                INSERT OR IGNORE INTO finance_migration_map(
                    owner_id, entity_type, legacy_id, finance_id, source_hash, migrated_at
                ) VALUES(?, 'budget', 'monthly-limit', ?, ?, ?)
                """,
                (
                    owner_id,
                    _stable_id("finance-budget-legacy", owner_id),
                    _source_hash({"monthly_limit_cents": amount_minor}),
                    _now(),
                ),
            )
            migrated_budget = True

        _reconcile(
            db,
            owner_id=owner_id,
            expected_count=len(legacy_rows) - pending,
            expected_sum=expected_sum,
        )

    return MigrationResult(
        inserted_transactions=inserted,
        migrated_budget=migrated_budget,
        already_migrated=inserted == 0,
        pending_transactions=pending,
    )
