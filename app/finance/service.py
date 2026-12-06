from __future__ import annotations

import hashlib
import json
import base64
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.auth.models import AuthUser
from app.finance.migration import migrate_legacy_finance
from app.finance.models import (
    AccountCreate,
    BudgetCreate,
    CategoryCreate,
    FinanceError,
    PayeeCreate,
    TagCreate,
    TransactionCreate,
)
from app.finance.store import FinanceStore
from app.finance.rules_engine import apply_rule, evaluate_rule
from app.finance.schedule_engine import next_occurrence
from app.finance.transaction_engine import validate_splits
from app.finance.importers import ParsedTransaction
from app.finance.importers.csv_import import CsvMapping, parse_csv_transactions
from app.finance.importers.ofx_import import parse_ofx_transactions
from app.finance.importers.qif_import import parse_qif_transactions
from app.finance.backup import (
    create_finance_backup,
    finance_csv,
    restore_finance_backup,
)
from app.finance.reports import report_cash_flow, report_net_worth, report_spending
from app.finance.budget_engine import compute_envelope_month
from app.finance.bank_sync import PROVIDERS, provider_by_name
from app.finance.sync import finance_sync_payload
from app.sync.service import SyncService


logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _owner(user: AuthUser) -> str:
    return user.user_id or user.username or "anonymous"


def _stable_id(prefix: str, *parts: str) -> str:
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:16]
    return f"{prefix}-{digest}"


def _record_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12]}"


def _clean_name(value: Any, label: str, limit: int = 120) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        raise FinanceError(f"{label}不能为空", code="invalid_name", status_code=422)
    return text[:limit]


def _clean_note(value: Any, limit: int = 1000) -> str:
    return " ".join(str(value or "").split())[:limit]


def _money_text(amount_minor: int, decimals: int = 2) -> str:
    sign = "-" if amount_minor < 0 else ""
    absolute = abs(int(amount_minor))
    if decimals == 0:
        return f"{sign}{absolute}"
    scale = 10**decimals
    return f"{sign}{absolute // scale}.{absolute % scale:0{decimals}d}"


class FinanceService:
    def __init__(
        self,
        store: FinanceStore,
        legacy_db_path: Path | None = None,
        sync_service: SyncService | None = None,
    ) -> None:
        self.store = store
        self.legacy_db_path = Path(legacy_db_path or store.db_path)
        self.sync_service = sync_service
        self.store.initialize()

    def _enqueue_transaction_sync(
        self,
        owner_id: str,
        transaction: dict[str, Any],
        *,
        deleted: bool = False,
    ) -> None:
        if self.sync_service is None or not transaction.get("id"):
            return
        snapshot = finance_sync_payload(transaction)
        try:
            self.sync_service.enqueue(
                owner_id=owner_id,
                entity_type=snapshot["entity_type"],
                entity_id=snapshot["entity_id"],
                payload=snapshot["payload"],
                idempotency_key=(
                    f"finance-transaction-{transaction.get('revision', 1)}-"
                    f"{uuid4().hex}"
                ),
                deleted_at=_now() if deleted else "",
            )
        except Exception:
            logger.warning(
                "Finance transaction saved locally but sync enqueue failed: %s",
                transaction.get("id"),
                exc_info=True,
            )

    @staticmethod
    def _budget_dict(row: Any) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "budget_type": row["budget_type"],
            "currency": row["currency"],
            "currency_decimals": row["currency_decimals"],
            "month_start_day": row["month_start_day"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "revision": row["revision"],
        }

    @staticmethod
    def _group_dict(row: Any, kind: str) -> dict[str, Any]:
        payload = {
            "id": row["id"],
            "budget_id": row["budget_id"],
            "name": row["name"],
            "position": row["position"],
            "hidden": bool(row["hidden"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "revision": row["revision"],
        }
        payload[f"{kind}_id"] = row["budget_id"]
        return payload

    @staticmethod
    def _account_dict(row: Any, balance_minor: int | None = None) -> dict[str, Any]:
        decimals = int(row["currency_decimals"]) if "currency_decimals" in row.keys() else 2
        opening_minor = int(row["opening_minor"])
        current_minor = opening_minor if balance_minor is None else int(balance_minor)
        return {
            "id": row["id"],
            "budget_id": row["budget_id"],
            "group_id": row["group_id"],
            "name": row["name"],
            "account_type": row["account_type"],
            "on_budget": bool(row["on_budget"]),
            "closed": bool(row["closed"]),
            "note": row["note"],
            "sort_order": row["sort_order"],
            "opening_balance": _money_text(opening_minor, decimals),
            "opening_balance_minor": opening_minor,
            "balance": _money_text(current_minor, decimals),
            "balance_minor": current_minor,
            "last_reconciled_on": row["last_reconciled_on"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "revision": row["revision"],
        }

    @staticmethod
    def _category_dict(row: Any) -> dict[str, Any]:
        return {
            "id": row["id"],
            "budget_id": row["budget_id"],
            "group_id": row["group_id"],
            "name": row["name"],
            "hidden": bool(row["hidden"]),
            "rollover": bool(row["rollover"]),
            "note": row["note"],
            "position": row["position"],
            "goal": row["goal_json"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "revision": row["revision"],
        }

    @staticmethod
    def _payee_dict(row: Any) -> dict[str, Any]:
        return {
            "id": row["id"],
            "budget_id": row["budget_id"],
            "name": row["name"],
            "note": row["note"],
            "location": row["location"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "revision": row["revision"],
        }

    @staticmethod
    def _tag_dict(row: Any) -> dict[str, Any]:
        return {
            "id": row["id"],
            "budget_id": row["budget_id"],
            "name": row["name"],
            "color": row["color"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "revision": row["revision"],
        }

    def _assert_budget(self, db: Any, owner_id: str, budget_id: str) -> Any:
        row = db.execute(
            "SELECT * FROM finance_budgets "
            "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
            (budget_id, owner_id),
        ).fetchone()
        if row is None:
            raise FinanceError("账本不存在", code="budget_not_found", status_code=404)
        return row

    def ensure_migrated(self, user: AuthUser) -> None:
        migrate_legacy_finance(
            store=self.store,
            owner_id=_owner(user),
            backup_path=None,
        )
        self._ensure_default_structure(_owner(user))

    def _ensure_default_structure(self, owner_id: str) -> tuple[str, str]:
        timestamp = _now()
        budget_id = _stable_id("finance-budget", owner_id)
        account_group_id = _stable_id("finance-account-group", owner_id, "cash")
        account_id = _stable_id("finance-account", owner_id, "cash")
        with self.store.transaction() as db:
            row = db.execute(
                "SELECT id FROM finance_budgets "
                "WHERE owner_id = ? AND deleted_at IS NULL "
                "ORDER BY created_at, id LIMIT 1",
                (owner_id,),
            ).fetchone()
            if row is None:
                db.execute(
                    """
                    INSERT INTO finance_budgets(
                        id, owner_id, name, budget_type, currency, currency_decimals,
                        month_start_day, created_at, updated_at
                    ) VALUES(?, ?, '生活账本', 'envelope', 'CNY', 2, 1, ?, ?)
                    """,
                    (budget_id, owner_id, timestamp, timestamp),
                )
            else:
                budget_id = row["id"]

            account_row = db.execute(
                "SELECT id FROM finance_accounts "
                "WHERE owner_id = ? AND budget_id = ? AND deleted_at IS NULL "
                "ORDER BY created_at, id LIMIT 1",
                (owner_id, budget_id),
            ).fetchone()
            if account_row is None:
                db.execute(
                    """
                    INSERT OR IGNORE INTO finance_account_groups(
                        id, owner_id, budget_id, name, position, created_at, updated_at
                    ) VALUES(?, ?, ?, '现金', 0, ?, ?)
                    """,
                    (
                        account_group_id,
                        owner_id,
                        budget_id,
                        timestamp,
                        timestamp,
                    ),
                )
                db.execute(
                    """
                    INSERT INTO finance_accounts(
                        id, owner_id, budget_id, group_id, name, account_type,
                        on_budget, opening_minor, sort_order, created_at, updated_at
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
            else:
                account_id = account_row["id"]
        return budget_id, account_id

    def _default_scope(self, owner_id: str) -> tuple[str, str]:
        self.ensure_migrated_for_owner(owner_id)
        with self.store.transaction() as db:
            budget = db.execute(
                "SELECT id FROM finance_budgets "
                "WHERE owner_id = ? AND deleted_at IS NULL "
                "ORDER BY created_at, id LIMIT 1",
                (owner_id,),
            ).fetchone()
            account = db.execute(
                "SELECT id FROM finance_accounts "
                "WHERE owner_id = ? AND budget_id = ? AND deleted_at IS NULL "
                "ORDER BY created_at, id LIMIT 1",
                (owner_id, budget["id"]),
            ).fetchone()
        return budget["id"], account["id"]

    def ensure_migrated_for_owner(self, owner_id: str) -> None:
        migrate_legacy_finance(store=self.store, owner_id=owner_id)
        self._ensure_default_structure(owner_id)

    def create_budget(self, user: AuthUser, payload: BudgetCreate) -> dict[str, Any]:
        owner_id = _owner(user)
        budget_id = _record_id("budget")
        timestamp = _now()
        with self.store.transaction() as db:
            db.execute(
                """
                INSERT INTO finance_budgets(
                    id, owner_id, name, budget_type, currency, currency_decimals,
                    month_start_day, created_at, updated_at
                ) VALUES(?, ?, ?, 'envelope', ?, 2, 1, ?, ?)
                """,
                (budget_id, owner_id, payload.name, payload.currency, timestamp, timestamp),
            )
            row = db.execute(
                "SELECT * FROM finance_budgets WHERE id = ?", (budget_id,)
            ).fetchone()
        return self._budget_dict(row)

    def list_budgets(self, user: AuthUser) -> dict[str, Any]:
        owner_id = _owner(user)
        self.ensure_migrated_for_owner(owner_id)
        with self.store.transaction() as db:
            rows = db.execute(
                "SELECT * FROM finance_budgets "
                "WHERE owner_id = ? AND deleted_at IS NULL "
                "ORDER BY created_at, id",
                (owner_id,),
            ).fetchall()
        return {"items": [self._budget_dict(row) for row in rows]}

    def get_budget(self, user: AuthUser, budget_id: str) -> dict[str, Any]:
        with self.store.transaction() as db:
            row = self._assert_budget(db, _owner(user), budget_id)
        return self._budget_dict(row)

    def update_budget(
        self,
        user: AuthUser,
        budget_id: str,
        patch: dict[str, Any],
    ) -> dict[str, Any]:
        allowed = {"name", "budget_type", "currency", "month_start_day"}
        updates = {key: patch[key] for key in allowed if key in patch}
        if "name" in updates:
            updates["name"] = _clean_name(updates["name"], "账本名称")
        if "currency" in updates:
            currency = str(updates["currency"]).upper()
            if len(currency) != 3 or not currency.isalpha():
                raise FinanceError("币种必须是三位字母代码", code="invalid_currency", status_code=422)
            updates["currency"] = currency
        if "budget_type" in updates and updates["budget_type"] not in {
            "envelope",
            "tracking",
        }:
            raise FinanceError("预算类型无效", code="invalid_budget_type", status_code=422)
        if "month_start_day" in updates:
            updates["month_start_day"] = int(updates["month_start_day"])
            if not 1 <= updates["month_start_day"] <= 28:
                raise FinanceError("月份起始日应在 1–28", code="invalid_month_start")
        if not updates:
            return self.get_budget(user, budget_id)
        assignments = ", ".join(f"{key} = ?" for key in updates)
        with self.store.transaction() as db:
            self._assert_budget(db, _owner(user), budget_id)
            db.execute(
                f"UPDATE finance_budgets SET {assignments}, "
                "updated_at = ?, revision = revision + 1 "
                "WHERE id = ? AND owner_id = ?",
                (*updates.values(), _now(), budget_id, _owner(user)),
            )
            row = db.execute(
                "SELECT * FROM finance_budgets WHERE id = ?", (budget_id,)
            ).fetchone()
        return self._budget_dict(row)

    def delete_budget(self, user: AuthUser, budget_id: str) -> bool:
        with self.store.transaction() as db:
            self._assert_budget(db, _owner(user), budget_id)
            cursor = db.execute(
                "UPDATE finance_budgets SET deleted_at = ?, updated_at = ?, "
                "revision = revision + 1 WHERE id = ? AND owner_id = ?",
                (_now(), _now(), budget_id, _owner(user)),
            )
        return cursor.rowcount > 0

    def create_account_group(
        self,
        user: AuthUser,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        budget_id = str(payload.get("budget_id") or "")
        group_id = _record_id("account-group")
        timestamp = _now()
        with self.store.transaction() as db:
            self._assert_budget(db, owner_id, budget_id)
            db.execute(
                """
                INSERT INTO finance_account_groups(
                    id, owner_id, budget_id, name, position, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    group_id,
                    owner_id,
                    budget_id,
                    _clean_name(payload.get("name"), "账户分组名称"),
                    int(payload.get("position") or 0),
                    timestamp,
                    timestamp,
                ),
            )
            row = db.execute(
                "SELECT * FROM finance_account_groups WHERE id = ?", (group_id,)
            ).fetchone()
        return self._group_dict(row, "account_group")

    def list_account_groups(
        self,
        user: AuthUser,
        budget_id: str | None = None,
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        where = "owner_id = ? AND deleted_at IS NULL"
        values: list[Any] = [owner_id]
        if budget_id:
            where += " AND budget_id = ?"
            values.append(budget_id)
        with self.store.transaction() as db:
            rows = db.execute(
                f"SELECT * FROM finance_account_groups WHERE {where} "
                "ORDER BY position, name, id",
                values,
            ).fetchall()
        return {"items": [self._group_dict(row, "account_group") for row in rows]}

    def create_account(
        self,
        user: AuthUser,
        payload: AccountCreate,
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        account_id = _record_id("account")
        timestamp = _now()
        with self.store.transaction() as db:
            self._assert_budget(db, owner_id, payload.budget_id)
            if payload.group_id:
                group = db.execute(
                    "SELECT 1 FROM finance_account_groups "
                    "WHERE id = ? AND owner_id = ? AND budget_id = ? AND deleted_at IS NULL",
                    (payload.group_id, owner_id, payload.budget_id),
                ).fetchone()
                if not group:
                    raise FinanceError(
                        "账户分组不存在",
                        code="account_group_not_found",
                        status_code=404,
                    )
            db.execute(
                """
                INSERT INTO finance_accounts(
                    id, owner_id, budget_id, group_id, name, account_type,
                    on_budget, opening_minor, sort_order, note, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, 0, ?, '', ?, ?)
                """,
                (
                    account_id,
                    owner_id,
                    payload.budget_id,
                    payload.group_id,
                    payload.name,
                    payload.account_type,
                    int(payload.on_budget),
                    int(payload.sort_order or 0) if hasattr(payload, "sort_order") else 0,
                    timestamp,
                    timestamp,
                ),
            )
            row = db.execute(
                """
                SELECT a.*, b.currency_decimals
                FROM finance_accounts a
                JOIN finance_budgets b ON b.id = a.budget_id
                WHERE a.id = ?
                """,
                (account_id,),
            ).fetchone()
        return self._account_dict(row)

    def list_accounts(
        self,
        user: AuthUser,
        budget_id: str | None = None,
        include_closed: bool = False,
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        where = "a.owner_id = ? AND a.deleted_at IS NULL"
        values: list[Any] = [owner_id]
        if budget_id:
            where += " AND a.budget_id = ?"
            values.append(budget_id)
        if not include_closed:
            where += " AND a.closed = 0"
        with self.store.transaction() as db:
            rows = db.execute(
                f"""
                SELECT a.*, b.currency_decimals,
                    a.opening_minor + COALESCE((
                        SELECT SUM(t.amount_minor) FROM finance_transactions t
                        WHERE t.owner_id = a.owner_id AND t.account_id = a.id
                          AND t.deleted_at IS NULL
                    ), 0) AS current_balance_minor
                FROM finance_accounts a
                JOIN finance_budgets b ON b.id = a.budget_id
                WHERE {where}
                ORDER BY a.sort_order, a.name, a.id
                """,
                values,
            ).fetchall()
        return {
            "items": [
                self._account_dict(row, row["current_balance_minor"]) for row in rows
            ]
        }

    def get_account(self, user: AuthUser, account_id: str) -> dict[str, Any]:
        owner_id = _owner(user)
        with self.store.transaction() as db:
            row = db.execute(
                """
                SELECT a.*, b.currency_decimals,
                    a.opening_minor + COALESCE((
                        SELECT SUM(t.amount_minor) FROM finance_transactions t
                        WHERE t.owner_id = a.owner_id AND t.account_id = a.id
                          AND t.deleted_at IS NULL
                    ), 0) AS current_balance_minor
                FROM finance_accounts a
                JOIN finance_budgets b ON b.id = a.budget_id
                WHERE a.id = ? AND a.owner_id = ? AND a.deleted_at IS NULL
                """,
                (account_id, owner_id),
            ).fetchone()
        if row is None:
            raise FinanceError("账户不存在", code="account_not_found", status_code=404)
        return self._account_dict(row, row["current_balance_minor"])

    def update_account(
        self,
        user: AuthUser,
        account_id: str,
        patch: dict[str, Any],
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        current = self.get_account(user, account_id)
        allowed = {
            "name",
            "group_id",
            "account_type",
            "on_budget",
            "closed",
            "note",
            "sort_order",
        }
        updates = {key: patch[key] for key in allowed if key in patch}
        if "name" in updates:
            updates["name"] = _clean_name(updates["name"], "账户名称")
        if "note" in updates:
            updates["note"] = _clean_note(updates["note"])
        if "account_type" in updates and updates["account_type"] not in {
            "cash",
            "checking",
            "savings",
            "credit",
            "investment",
            "loan",
            "mortgage",
            "debt",
            "other",
        }:
            raise FinanceError("账户类型无效", code="invalid_account_type", status_code=422)
        for key in {"on_budget", "closed"} & updates.keys():
            updates[key] = int(bool(updates[key]))
        if not updates:
            return current
        assignments = ", ".join(f"{key} = ?" for key in updates)
        with self.store.transaction() as db:
            if updates.get("group_id"):
                group = db.execute(
                    "SELECT 1 FROM finance_account_groups "
                    "WHERE id = ? AND owner_id = ? AND budget_id = ? "
                    "AND deleted_at IS NULL",
                    (updates["group_id"], owner_id, current["budget_id"]),
                ).fetchone()
                if not group:
                    raise FinanceError(
                        "账户分组不存在",
                        code="account_group_not_found",
                        status_code=404,
                    )
            db.execute(
                f"UPDATE finance_accounts SET {assignments}, "
                "updated_at = ?, revision = revision + 1 "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (*updates.values(), _now(), account_id, owner_id),
            )
        return self.get_account(user, account_id)

    def delete_account(
        self,
        user: AuthUser,
        account_id: str,
        reassign_to: str | None = None,
    ) -> bool:
        owner_id = _owner(user)
        account = self.get_account(user, account_id)
        with self.store.transaction() as db:
            in_use = db.execute(
                "SELECT COUNT(*) FROM finance_transactions "
                "WHERE owner_id = ? AND account_id = ? AND deleted_at IS NULL",
                (owner_id, account_id),
            ).fetchone()[0]
            if in_use:
                if not reassign_to:
                    raise FinanceError(
                        "账户仍有交易，删除前需要选择迁移账户",
                        code="account_in_use",
                        status_code=409,
                    )
                if reassign_to == account_id:
                    raise FinanceError(
                        "迁移目标不能是当前账户",
                        code="invalid_reassign_target",
                        status_code=422,
                    )
                target = db.execute(
                    "SELECT 1 FROM finance_accounts "
                    "WHERE id = ? AND owner_id = ? AND budget_id = ? "
                    "AND deleted_at IS NULL",
                    (reassign_to, owner_id, account["budget_id"]),
                ).fetchone()
                if not target:
                    raise FinanceError(
                        "迁移目标账户不存在",
                        code="account_not_found",
                        status_code=404,
                    )
                db.execute(
                    "UPDATE finance_transactions SET account_id = ?, updated_at = ?, "
                    "revision = revision + 1 "
                    "WHERE owner_id = ? AND account_id = ?",
                    (reassign_to, _now(), owner_id, account_id),
                )
                db.execute(
                    "UPDATE finance_schedules SET account_id = ?, updated_at = ?, "
                    "revision = revision + 1 "
                    "WHERE owner_id = ? AND account_id = ?",
                    (reassign_to, _now(), owner_id, account_id),
                )
            cursor = db.execute(
                "UPDATE finance_accounts SET deleted_at = ?, updated_at = ?, "
                "revision = revision + 1 "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (_now(), _now(), account_id, owner_id),
            )
        return cursor.rowcount > 0

    def create_category_group(
        self,
        user: AuthUser,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        budget_id = str(payload.get("budget_id") or "")
        kind = str(payload.get("kind") or "expense")
        if kind not in {"income", "expense", "credit"}:
            raise FinanceError("分类组类型无效", code="invalid_category_kind", status_code=422)
        group_id = _record_id("category-group")
        timestamp = _now()
        with self.store.transaction() as db:
            self._assert_budget(db, owner_id, budget_id)
            db.execute(
                """
                INSERT INTO finance_category_groups(
                    id, owner_id, budget_id, name, kind, position, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    group_id,
                    owner_id,
                    budget_id,
                    _clean_name(payload.get("name"), "分类组名称"),
                    kind,
                    int(payload.get("position") or 0),
                    timestamp,
                    timestamp,
                ),
            )
            row = db.execute(
                "SELECT * FROM finance_category_groups WHERE id = ?", (group_id,)
            ).fetchone()
        payload = self._group_dict(row, "category_group")
        payload["kind"] = row["kind"]
        return payload

    def list_category_groups(
        self,
        user: AuthUser,
        budget_id: str | None = None,
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        where = "owner_id = ? AND deleted_at IS NULL"
        values: list[Any] = [owner_id]
        if budget_id:
            where += " AND budget_id = ?"
            values.append(budget_id)
        with self.store.transaction() as db:
            rows = db.execute(
                f"SELECT * FROM finance_category_groups WHERE {where} "
                "ORDER BY position, name, id",
                values,
            ).fetchall()
        items = []
        for row in rows:
            item = self._group_dict(row, "category_group")
            item["kind"] = row["kind"]
            items.append(item)
        return {"items": items}

    def create_category(
        self,
        user: AuthUser,
        payload: CategoryCreate,
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        category_id = _record_id("category")
        timestamp = _now()
        with self.store.transaction() as db:
            self._assert_budget(db, owner_id, payload.budget_id)
            group = db.execute(
                "SELECT 1 FROM finance_category_groups "
                "WHERE id = ? AND owner_id = ? AND budget_id = ? AND deleted_at IS NULL",
                (payload.group_id, owner_id, payload.budget_id),
            ).fetchone()
            if not group:
                raise FinanceError(
                    "分类组不存在",
                    code="category_group_not_found",
                    status_code=404,
                )
            db.execute(
                """
                INSERT INTO finance_categories(
                    id, owner_id, budget_id, group_id, name, hidden, rollover,
                    note, position, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, 1, '', 0, ?, ?)
                """,
                (
                    category_id,
                    owner_id,
                    payload.budget_id,
                    payload.group_id,
                    payload.name,
                    int(payload.hidden),
                    timestamp,
                    timestamp,
                ),
            )
            row = db.execute(
                "SELECT * FROM finance_categories WHERE id = ?", (category_id,)
            ).fetchone()
        return self._category_dict(row)

    def list_categories(
        self,
        user: AuthUser,
        budget_id: str,
        include_hidden: bool = False,
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        where = "owner_id = ? AND budget_id = ? AND deleted_at IS NULL"
        values: list[Any] = [owner_id, budget_id]
        if not include_hidden:
            where += " AND hidden = 0"
        with self.store.transaction() as db:
            rows = db.execute(
                f"SELECT * FROM finance_categories WHERE {where} "
                "ORDER BY position, name, id",
                values,
            ).fetchall()
        return {"items": [self._category_dict(row) for row in rows]}

    def get_category(self, user: AuthUser, category_id: str) -> dict[str, Any]:
        with self.store.transaction() as db:
            row = db.execute(
                "SELECT * FROM finance_categories "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (category_id, _owner(user)),
            ).fetchone()
        if row is None:
            raise FinanceError("分类不存在", code="category_not_found", status_code=404)
        return self._category_dict(row)

    def update_category(
        self,
        user: AuthUser,
        category_id: str,
        patch: dict[str, Any],
    ) -> dict[str, Any]:
        allowed = {"name", "hidden", "rollover", "note", "position", "group_id"}
        updates = {key: patch[key] for key in allowed if key in patch}
        if "name" in updates:
            updates["name"] = _clean_name(updates["name"], "分类名称")
        if "note" in updates:
            updates["note"] = _clean_note(updates["note"])
        for key in {"hidden", "rollover"} & updates.keys():
            updates[key] = int(bool(updates[key]))
        if not updates:
            return self.get_category(user, category_id)
        assignments = ", ".join(f"{key} = ?" for key in updates)
        current = self.get_category(user, category_id)
        with self.store.transaction() as db:
            if updates.get("group_id"):
                group = db.execute(
                    "SELECT 1 FROM finance_category_groups "
                    "WHERE id = ? AND owner_id = ? AND budget_id = ? "
                    "AND deleted_at IS NULL",
                    (updates["group_id"], _owner(user), current["budget_id"]),
                ).fetchone()
                if not group:
                    raise FinanceError(
                        "分类组不存在",
                        code="category_group_not_found",
                        status_code=404,
                    )
            cursor = db.execute(
                f"UPDATE finance_categories SET {assignments}, "
                "updated_at = ?, revision = revision + 1 "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (*updates.values(), _now(), category_id, _owner(user)),
            )
            if not cursor.rowcount:
                raise FinanceError("分类不存在", code="category_not_found", status_code=404)
        return self.get_category(user, category_id)

    def delete_category(
        self,
        user: AuthUser,
        category_id: str,
        reassign_to: str | None = None,
    ) -> bool:
        owner_id = _owner(user)
        self.get_category(user, category_id)
        with self.store.transaction() as db:
            if reassign_to:
                target = db.execute(
                    "SELECT 1 FROM finance_categories "
                    "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                    (reassign_to, owner_id),
                ).fetchone()
                if not target or reassign_to == category_id:
                    raise FinanceError(
                        "迁移目标分类无效",
                        code="invalid_reassign_target",
                        status_code=422,
                    )
                db.execute(
                    "UPDATE finance_transactions SET category_id = ?, updated_at = ?, "
                    "revision = revision + 1 "
                    "WHERE owner_id = ? AND category_id = ?",
                    (reassign_to, _now(), owner_id, category_id),
                )
                db.execute(
                    "UPDATE finance_transaction_splits SET category_id = ?, updated_at = ? "
                    "WHERE owner_id = ? AND category_id = ?",
                    (reassign_to, _now(), owner_id, category_id),
                )
            cursor = db.execute(
                "UPDATE finance_categories SET deleted_at = ?, updated_at = ?, "
                "revision = revision + 1 "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (_now(), _now(), category_id, owner_id),
            )
        return cursor.rowcount > 0

    def create_payee(self, user: AuthUser, payload: PayeeCreate) -> dict[str, Any]:
        owner_id = _owner(user)
        payee_id = _record_id("payee")
        timestamp = _now()
        with self.store.transaction() as db:
            self._assert_budget(db, owner_id, payload.budget_id)
            db.execute(
                """
                INSERT INTO finance_payees(
                    id, owner_id, budget_id, name, note, location, created_at, updated_at
                ) VALUES(?, ?, ?, ?, '', '', ?, ?)
                """,
                (
                    payee_id,
                    owner_id,
                    payload.budget_id,
                    payload.name,
                    timestamp,
                    timestamp,
                ),
            )
            row = db.execute(
                "SELECT * FROM finance_payees WHERE id = ?", (payee_id,)
            ).fetchone()
        return self._payee_dict(row)

    def list_payees(
        self,
        user: AuthUser,
        budget_id: str | None = None,
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        where = "owner_id = ? AND deleted_at IS NULL"
        values: list[Any] = [owner_id]
        if budget_id:
            where += " AND budget_id = ?"
            values.append(budget_id)
        with self.store.transaction() as db:
            rows = db.execute(
                f"SELECT * FROM finance_payees WHERE {where} ORDER BY name, id",
                values,
            ).fetchall()
        return {"items": [self._payee_dict(row) for row in rows]}

    def get_payee(self, user: AuthUser, payee_id: str) -> dict[str, Any]:
        with self.store.transaction() as db:
            row = db.execute(
                "SELECT * FROM finance_payees "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (payee_id, _owner(user)),
            ).fetchone()
        if row is None:
            raise FinanceError("收款方不存在", code="payee_not_found", status_code=404)
        return self._payee_dict(row)

    def update_payee(
        self,
        user: AuthUser,
        payee_id: str,
        patch: dict[str, Any],
    ) -> dict[str, Any]:
        updates: dict[str, Any] = {}
        if "name" in patch:
            updates["name"] = _clean_name(patch["name"], "收款方名称")
        if "note" in patch:
            updates["note"] = _clean_note(patch["note"])
        if "location" in patch:
            updates["location"] = _clean_note(patch["location"], 300)
        if not updates:
            return self.get_payee(user, payee_id)
        assignments = ", ".join(f"{key} = ?" for key in updates)
        with self.store.transaction() as db:
            cursor = db.execute(
                f"UPDATE finance_payees SET {assignments}, updated_at = ?, "
                "revision = revision + 1 WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NULL",
                (*updates.values(), _now(), payee_id, _owner(user)),
            )
            if not cursor.rowcount:
                raise FinanceError("收款方不存在", code="payee_not_found", status_code=404)
        return self.get_payee(user, payee_id)

    def delete_payee(self, user: AuthUser, payee_id: str) -> bool:
        with self.store.transaction() as db:
            cursor = db.execute(
                "UPDATE finance_payees SET deleted_at = ?, updated_at = ?, "
                "revision = revision + 1 WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NULL",
                (_now(), _now(), payee_id, _owner(user)),
            )
        return cursor.rowcount > 0

    def create_tag(self, user: AuthUser, payload: TagCreate) -> dict[str, Any]:
        owner_id = _owner(user)
        tag_id = _record_id("tag")
        timestamp = _now()
        try:
            with self.store.transaction() as db:
                self._assert_budget(db, owner_id, payload.budget_id)
                db.execute(
                    """
                    INSERT INTO finance_tags(
                        id, owner_id, budget_id, name, color, created_at, updated_at
                    ) VALUES(?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        tag_id,
                        owner_id,
                        payload.budget_id,
                        payload.name,
                        payload.color,
                        timestamp,
                        timestamp,
                    ),
                )
                row = db.execute(
                    "SELECT * FROM finance_tags WHERE id = ?", (tag_id,)
                ).fetchone()
        except Exception as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise FinanceError(
                    "同名标签已存在",
                    code="tag_exists",
                    status_code=409,
                ) from exc
            raise
        return self._tag_dict(row)

    def list_tags(
        self,
        user: AuthUser,
        budget_id: str | None = None,
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        where = "owner_id = ? AND deleted_at IS NULL"
        values: list[Any] = [owner_id]
        if budget_id:
            where += " AND budget_id = ?"
            values.append(budget_id)
        with self.store.transaction() as db:
            rows = db.execute(
                f"SELECT * FROM finance_tags WHERE {where} ORDER BY name, id",
                values,
            ).fetchall()
        return {"items": [self._tag_dict(row) for row in rows]}

    def get_tag(self, user: AuthUser, tag_id: str) -> dict[str, Any]:
        with self.store.transaction() as db:
            row = db.execute(
                "SELECT * FROM finance_tags "
                "WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (tag_id, _owner(user)),
            ).fetchone()
        if row is None:
            raise FinanceError("标签不存在", code="tag_not_found", status_code=404)
        return self._tag_dict(row)

    def update_tag(
        self,
        user: AuthUser,
        tag_id: str,
        patch: dict[str, Any],
    ) -> dict[str, Any]:
        updates: dict[str, Any] = {}
        if "name" in patch:
            updates["name"] = _clean_name(patch["name"], "标签名称", 60)
        if "color" in patch:
            updates["color"] = str(patch["color"])[:32]
        if not updates:
            return self.get_tag(user, tag_id)
        assignments = ", ".join(f"{key} = ?" for key in updates)
        try:
            with self.store.transaction() as db:
                cursor = db.execute(
                    f"UPDATE finance_tags SET {assignments}, updated_at = ?, "
                    "revision = revision + 1 WHERE id = ? AND owner_id = ? "
                    "AND deleted_at IS NULL",
                    (*updates.values(), _now(), tag_id, _owner(user)),
                )
                if not cursor.rowcount:
                    raise FinanceError(
                        "标签不存在", code="tag_not_found", status_code=404
                    )
        except Exception as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise FinanceError(
                    "同名标签已存在", code="tag_exists", status_code=409
                ) from exc
            raise
        return self.get_tag(user, tag_id)

    def delete_tag(self, user: AuthUser, tag_id: str) -> bool:
        with self.store.transaction() as db:
            cursor = db.execute(
                "UPDATE finance_tags SET deleted_at = ?, updated_at = ?, "
                "revision = revision + 1 WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NULL",
                (_now(), _now(), tag_id, _owner(user)),
            )
        return cursor.rowcount > 0

    def _transaction_dict(self, db: Any, row: Any) -> dict[str, Any]:
        splits = [
            {
                "id": item["id"],
                "category_id": item["category_id"],
                "category_name": item["category_name"],
                "amount_minor": item["amount_minor"],
                "amount": _money_text(item["amount_minor"]),
                "note": item["note"],
                "sort_order": item["sort_order"],
            }
            for item in db.execute(
                """
                SELECT s.*, COALESCE(c.name, '') AS category_name
                FROM finance_transaction_splits s
                LEFT JOIN finance_categories c ON c.id = s.category_id
                WHERE s.owner_id = ? AND s.transaction_id = ?
                ORDER BY s.sort_order, s.id
                """,
                (row["owner_id"], row["id"]),
            ).fetchall()
        ]
        tags = [
            self._tag_dict(item)
            for item in db.execute(
                """
                SELECT g.* FROM finance_tags g
                JOIN finance_transaction_tags m ON m.tag_id = g.id
                WHERE m.owner_id = ? AND m.transaction_id = ?
                ORDER BY g.name, g.id
                """,
                (row["owner_id"], row["id"]),
            ).fetchall()
        ]
        decimals = int(row["currency_decimals"])
        return {
            "id": row["id"],
            "budget_id": row["budget_id"],
            "account_id": row["account_id"],
            "account_name": row["account_name"],
            "occurred_on": row["occurred_on"],
            "amount_minor": row["amount_minor"],
            "amount": _money_text(row["amount_minor"], decimals),
            "currency_decimals": decimals,
            "payee_id": row["payee_id"],
            "payee_name": row["payee_name"],
            "imported_payee": row["imported_payee"],
            "category_id": row["category_id"],
            "category_name": row["category_name"],
            "note": row["note"],
            "cleared": bool(row["cleared"]),
            "reconciled": bool(row["reconciled"]),
            "parent_id": row["parent_id"],
            "transfer_group_id": row["transfer_group_id"],
            "transfer_peer_id": row["transfer_peer_id"],
            "schedule_id": row["schedule_id"],
            "imported_id": row["imported_id"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "revision": row["revision"],
            "splits": splits,
            "tags": tags,
        }

    def _get_transaction_row(self, db: Any, owner_id: str, transaction_id: str) -> Any:
        row = db.execute(
            """
            SELECT t.*, a.name AS account_name,
                   p.name AS payee_name,
                   c.name AS category_name,
                   b.currency_decimals
            FROM finance_transactions t
            JOIN finance_accounts a ON a.id = t.account_id
            JOIN finance_budgets b ON b.id = t.budget_id
            LEFT JOIN finance_payees p ON p.id = t.payee_id
            LEFT JOIN finance_categories c ON c.id = t.category_id
            WHERE t.id = ? AND t.owner_id = ? AND t.deleted_at IS NULL
            """,
            (transaction_id, owner_id),
        ).fetchone()
        if row is None:
            raise FinanceError(
                "交易不存在",
                code="transaction_not_found",
                status_code=404,
            )
        return row

    def get_transaction(self, user: AuthUser, transaction_id: str) -> dict[str, Any]:
        with self.store.transaction() as db:
            row = self._get_transaction_row(db, _owner(user), transaction_id)
            return self._transaction_dict(db, row)

    def list_transactions(
        self,
        user: AuthUser,
        filters: dict[str, Any],
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        clauses = ["t.owner_id = ?", "t.deleted_at IS NULL", "t.parent_id IS NULL"]
        values: list[Any] = [owner_id]
        budget_id = filters.get("budget_id")
        if budget_id:
            clauses.append("t.budget_id = ?")
            values.append(str(budget_id))
        for field, column in (
            ("account_id", "t.account_id"),
            ("category_id", "t.category_id"),
            ("payee_id", "t.payee_id"),
        ):
            value = filters.get(field)
            if value:
                clauses.append(f"{column} = ?")
                values.append(str(value))
        if filters.get("tag_id"):
            clauses.append(
                "EXISTS (SELECT 1 FROM finance_transaction_tags m "
                "WHERE m.owner_id = t.owner_id AND m.transaction_id = t.id "
                "AND m.tag_id = ?)"
            )
            values.append(str(filters["tag_id"]))
        if filters.get("date_from"):
            clauses.append("t.occurred_on >= ?")
            values.append(str(filters["date_from"]))
        if filters.get("date_to"):
            clauses.append("t.occurred_on <= ?")
            values.append(str(filters["date_to"]))
        if filters.get("cleared") is not None:
            clauses.append("t.cleared = ?")
            values.append(int(bool(filters["cleared"])))
        if filters.get("reconciled") is not None:
            clauses.append("t.reconciled = ?")
            values.append(int(bool(filters["reconciled"])))
        query_text = str(filters.get("query") or "").strip()
        if query_text:
            pattern = f"%{query_text}%"
            clauses.append(
                "(t.note LIKE ? OR t.imported_payee LIKE ? OR "
                "p.name LIKE ? OR c.name LIKE ? OR EXISTS ("
                "SELECT 1 FROM finance_transaction_tags m "
                "JOIN finance_tags g ON g.id = m.tag_id "
                "WHERE m.owner_id = t.owner_id AND m.transaction_id = t.id "
                "AND g.name LIKE ?))"
            )
            values.extend([pattern] * 5)
        where = " AND ".join(clauses)
        limit = max(1, min(int(filters.get("limit") or 100), 500))
        offset = max(0, int(filters.get("offset") or 0))
        with self.store.transaction() as db:
            total = int(
                db.execute(
                    f"""
                    SELECT COUNT(*)
                    FROM finance_transactions t
                    LEFT JOIN finance_payees p ON p.id = t.payee_id
                    LEFT JOIN finance_categories c ON c.id = t.category_id
                    WHERE {where}
                    """,
                    values,
                ).fetchone()[0]
            )
            rows = db.execute(
                f"""
                SELECT t.*, a.name AS account_name, p.name AS payee_name,
                       c.name AS category_name, b.currency_decimals
                FROM finance_transactions t
                JOIN finance_accounts a ON a.id = t.account_id
                JOIN finance_budgets b ON b.id = t.budget_id
                LEFT JOIN finance_payees p ON p.id = t.payee_id
                LEFT JOIN finance_categories c ON c.id = t.category_id
                WHERE {where}
                ORDER BY t.occurred_on DESC, t.created_at DESC, t.id DESC
                LIMIT ? OFFSET ?
                """,
                [*values, limit, offset],
            ).fetchall()
            items = [self._transaction_dict(db, row) for row in rows]
        return {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    def bulk_transactions(
        self,
        user: AuthUser,
        action: str,
        ids: list[str],
        patch: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        unique_ids = list(dict.fromkeys(str(value) for value in ids if value))
        if not unique_ids:
            raise FinanceError("至少选择一条交易", code="empty_selection", status_code=422)
        if action == "update":
            updated = 0
            for transaction_id in unique_ids:
                self.update_transaction(user, transaction_id, patch or {})
                updated += 1
            return {"updated": updated}
        if action == "delete":
            deleted = 0
            for transaction_id in unique_ids:
                if self.delete_transaction(user, transaction_id):
                    deleted += 1
            return {"deleted": deleted}
        if action == "reconcile":
            owner_id = _owner(user)
            with self.store.transaction() as db:
                placeholders = ",".join("?" for _ in unique_ids)
                cursor = db.execute(
                    f"UPDATE finance_transactions SET reconciled = 1, cleared = 1, "
                    f"updated_at = ?, revision = revision + 1 "
                    f"WHERE owner_id = ? AND id IN ({placeholders}) "
                    f"AND deleted_at IS NULL",
                    (_now(), owner_id, *unique_ids),
                )
            return {"reconciled": cursor.rowcount}
        raise FinanceError("未知批量操作", code="invalid_bulk_action", status_code=422)

    def merge_transactions(
        self,
        user: AuthUser,
        survivor_id: str,
        duplicate_ids: list[str],
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        duplicates = [value for value in dict.fromkeys(duplicate_ids) if value != survivor_id]
        if not duplicates:
            raise FinanceError("至少提供一个重复交易", code="empty_selection", status_code=422)
        with self.store.transaction() as db:
            survivor = self._get_transaction_row(db, owner_id, survivor_id)
            rows = [
                self._get_transaction_row(db, owner_id, transaction_id)
                for transaction_id in duplicates
            ]
            if any(row["budget_id"] != survivor["budget_id"] for row in rows):
                raise FinanceError(
                    "只能合并同一账本中的交易",
                    code="merge_budget_mismatch",
                    status_code=422,
                )
            if any(row["reconciled"] for row in rows) or survivor["reconciled"]:
                raise FinanceError(
                    "已对账交易不能合并",
                    code="transaction_reconciled",
                    status_code=409,
                )
            cleared = int(survivor["cleared"]) or any(bool(row["cleared"]) for row in rows)
            note = survivor["note"] or next(
                (row["note"] for row in rows if row["note"]),
                "",
            )
            payee_id = survivor["payee_id"] or next(
                (row["payee_id"] for row in rows if row["payee_id"]),
                None,
            )
            category_id = survivor["category_id"] or next(
                (row["category_id"] for row in rows if row["category_id"]),
                None,
            )
            survivor_splits = db.execute(
                "SELECT * FROM finance_transaction_splits "
                "WHERE owner_id = ? AND transaction_id = ? ORDER BY sort_order, id",
                (owner_id, survivor_id),
            ).fetchall()
            if not survivor_splits:
                split_source = next(
                    (
                        row
                        for row in rows
                        if row["amount_minor"] == survivor["amount_minor"]
                        and db.execute(
                            "SELECT 1 FROM finance_transaction_splits "
                            "WHERE owner_id = ? AND transaction_id = ? LIMIT 1",
                            (owner_id, row["id"]),
                        ).fetchone()
                    ),
                    None,
                )
                if split_source is not None:
                    source_splits = db.execute(
                        "SELECT * FROM finance_transaction_splits "
                        "WHERE owner_id = ? AND transaction_id = ? "
                        "ORDER BY sort_order, id",
                        (owner_id, split_source["id"]),
                    ).fetchall()
                    for index, split in enumerate(source_splits):
                        db.execute(
                            """
                            INSERT INTO finance_transaction_splits(
                                id, owner_id, transaction_id, category_id,
                                amount_minor, note, sort_order, created_at, updated_at
                            ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                _record_id("split"),
                                owner_id,
                                survivor_id,
                                split["category_id"],
                                split["amount_minor"],
                                split["note"],
                                index,
                                _now(),
                                _now(),
                            ),
                        )
                    category_id = None
            db.execute(
                """
                UPDATE finance_transactions
                SET cleared = ?, note = ?, payee_id = ?, category_id = ?,
                    updated_at = ?, revision = revision + 1
                WHERE id = ? AND owner_id = ?
                """,
                (
                    cleared,
                    note,
                    payee_id,
                    category_id,
                    _now(),
                    survivor_id,
                    owner_id,
                ),
            )
            for transaction_id in duplicates:
                db.execute(
                    """
                    INSERT OR IGNORE INTO finance_transaction_tags(
                        owner_id, transaction_id, tag_id
                    )
                    SELECT owner_id, ?, tag_id
                    FROM finance_transaction_tags
                    WHERE owner_id = ? AND transaction_id = ?
                    """,
                    (survivor_id, owner_id, transaction_id),
                )
            placeholders = ",".join("?" for _ in duplicates)
            db.execute(
                f"UPDATE finance_transactions SET deleted_at = ?, updated_at = ?, "
                f"revision = revision + 1 WHERE owner_id = ? "
                f"AND id IN ({placeholders})",
                (_now(), _now(), owner_id, *duplicates),
            )
        return {"merged": len(duplicates), "survivor_id": survivor_id}

    def _validate_transaction_refs(
        self,
        db: Any,
        owner_id: str,
        budget_id: str,
        *,
        payee_id: str | None,
        category_id: str | None,
        tag_ids: list[str],
        splits: list[Any],
    ) -> None:
        if payee_id:
            exists = db.execute(
                "SELECT 1 FROM finance_payees WHERE id = ? AND owner_id = ? "
                "AND budget_id = ? AND deleted_at IS NULL",
                (payee_id, owner_id, budget_id),
            ).fetchone()
            if not exists:
                raise FinanceError("收款方不存在", code="payee_not_found", status_code=404)
        if category_id:
            exists = db.execute(
                "SELECT 1 FROM finance_categories WHERE id = ? AND owner_id = ? "
                "AND budget_id = ? AND deleted_at IS NULL",
                (category_id, owner_id, budget_id),
            ).fetchone()
            if not exists:
                raise FinanceError("分类不存在", code="category_not_found", status_code=404)
        for split in splits:
            exists = db.execute(
                "SELECT 1 FROM finance_categories WHERE id = ? AND owner_id = ? "
                "AND budget_id = ? AND deleted_at IS NULL",
                (split.category_id, owner_id, budget_id),
            ).fetchone()
            if not exists:
                raise FinanceError("拆分分类不存在", code="category_not_found", status_code=404)
        for tag_id in tag_ids:
            exists = db.execute(
                "SELECT 1 FROM finance_tags WHERE id = ? AND owner_id = ? "
                "AND budget_id = ? AND deleted_at IS NULL",
                (tag_id, owner_id, budget_id),
            ).fetchone()
            if not exists:
                raise FinanceError("标签不存在", code="tag_not_found", status_code=404)

    def _insert_transaction(
        self,
        db: Any,
        *,
        owner_id: str,
        payload: TransactionCreate,
        transaction_id: str | None = None,
        transfer_group_id: str | None = None,
        transfer_peer_id: str | None = None,
    ) -> str:
        transaction_id = transaction_id or _record_id("transaction")
        timestamp = _now()
        db.execute(
            """
            INSERT INTO finance_transactions(
                id, owner_id, budget_id, account_id, occurred_on, amount_minor,
                currency_decimals, payee_id, category_id, note, cleared,
                transfer_group_id, transfer_peer_id, created_at, updated_at
            ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                transaction_id,
                owner_id,
                payload.budget_id,
                payload.account_id,
                payload.occurred_on.isoformat(),
                payload.amount_minor,
                payload.currency_decimals,
                payload.payee_id,
                payload.category_id,
                payload.note,
                int(payload.cleared),
                transfer_group_id,
                transfer_peer_id,
                timestamp,
                timestamp,
            ),
        )
        for index, split in enumerate(payload.splits):
            db.execute(
                """
                INSERT INTO finance_transaction_splits(
                    id, owner_id, transaction_id, category_id, amount_minor,
                    note, sort_order, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    _record_id("split"),
                    owner_id,
                    transaction_id,
                    split.category_id,
                    split.amount_minor,
                    split.note,
                    index,
                    timestamp,
                    timestamp,
                ),
            )
        for tag_id in dict.fromkeys(payload.tag_ids):
            db.execute(
                "INSERT INTO finance_transaction_tags(owner_id, transaction_id, tag_id) "
                "VALUES(?, ?, ?)",
                (owner_id, transaction_id, tag_id),
            )
        return transaction_id

    def _apply_enabled_rules(
        self,
        db: Any,
        owner_id: str,
        budget_id: str,
        transaction_id: str,
    ) -> None:
        row = self._get_transaction_row(db, owner_id, transaction_id)
        transaction = self._transaction_dict(db, row)
        current = {
            **transaction,
            "payee": transaction.get("payee_name") or "",
            "category": transaction.get("category_name") or "",
        }
        rules = db.execute(
            "SELECT * FROM finance_rules WHERE owner_id = ? AND budget_id = ? "
            "AND enabled = 1 AND deleted_at IS NULL "
            "ORDER BY position, created_at, id",
            (owner_id, budget_id),
        ).fetchall()
        updates: dict[str, Any] = {}
        for rule_row in rules:
            rule = self._rule_dict(rule_row)
            specification = {
                "match": rule["match_mode"],
                "conditions": rule["conditions"],
                "actions": rule["actions"],
            }
            if not evaluate_rule(specification, current):
                continue
            current = apply_rule(specification, current)
            for key in ("payee_id", "category_id", "note", "cleared"):
                if key in current:
                    updates[key] = current[key]
        if not updates:
            return
        if "cleared" in updates:
            updates["cleared"] = int(bool(updates["cleared"]))
        assignments = ", ".join(f"{key} = ?" for key in updates)
        db.execute(
            f"UPDATE finance_transactions SET {assignments}, updated_at = ?, "
            "revision = revision + 1 WHERE id = ? AND owner_id = ?",
            (*updates.values(), _now(), transaction_id, owner_id),
        )

    def create_transaction(
        self,
        user: AuthUser,
        payload: TransactionCreate,
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        validate_splits(
            payload.amount_minor,
            [split.amount_minor for split in payload.splits],
        ) if payload.splits else None
        transaction_id = _record_id("transaction")
        with self.store.transaction() as db:
            self._assert_budget(db, owner_id, payload.budget_id)
            account = db.execute(
                "SELECT 1 FROM finance_accounts "
                "WHERE id = ? AND owner_id = ? AND budget_id = ? "
                "AND deleted_at IS NULL",
                (payload.account_id, owner_id, payload.budget_id),
            ).fetchone()
            if not account:
                raise FinanceError("账户不存在", code="account_not_found", status_code=404)
            self._validate_transaction_refs(
                db,
                owner_id,
                payload.budget_id,
                payee_id=payload.payee_id,
                category_id=payload.category_id,
                tag_ids=payload.tag_ids,
                splits=payload.splits,
            )
            self._insert_transaction(
                db,
                owner_id=owner_id,
                payload=payload,
                transaction_id=transaction_id,
            )
            self._apply_enabled_rules(
                db,
                owner_id,
                payload.budget_id,
                transaction_id,
            )
            row = self._get_transaction_row(db, owner_id, transaction_id)
            result = self._transaction_dict(db, row)
        self._enqueue_transaction_sync(owner_id, result)
        return result

    def update_transaction(
        self,
        user: AuthUser,
        transaction_id: str,
        patch: dict[str, Any],
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        with self.store.transaction() as db:
            row = self._get_transaction_row(db, owner_id, transaction_id)
            if row["reconciled"] and not patch.get("force_unlock"):
                raise FinanceError(
                    "已对账交易需要先解锁",
                    code="transaction_reconciled",
                    status_code=409,
                )
            allowed = {
                "occurred_on",
                "payee_id",
                "category_id",
                "note",
                "cleared",
            }
            updates = {key: patch[key] for key in allowed if key in patch}
            if "note" in updates:
                updates["note"] = _clean_note(updates["note"])
            if "cleared" in updates:
                updates["cleared"] = int(bool(updates["cleared"]))
            tag_ids = (
                [str(value) for value in patch.get("tag_ids", [])]
                if "tag_ids" in patch
                else [
                    item["id"]
                    for item in db.execute(
                        "SELECT tag_id AS id FROM finance_transaction_tags "
                        "WHERE owner_id = ? AND transaction_id = ?",
                        (owner_id, transaction_id),
                    ).fetchall()
                ]
            )
            self._validate_transaction_refs(
                db,
                owner_id,
                row["budget_id"],
                payee_id=updates.get("payee_id", row["payee_id"]),
                category_id=updates.get("category_id", row["category_id"]),
                tag_ids=tag_ids,
                splits=[],
            )
            if updates:
                assignments = ", ".join(f"{key} = ?" for key in updates)
                db.execute(
                    f"UPDATE finance_transactions SET {assignments}, "
                    "updated_at = ?, revision = revision + 1 "
                    "WHERE id = ? AND owner_id = ?",
                    (*updates.values(), _now(), transaction_id, owner_id),
                )
            if "tag_ids" in patch:
                db.execute(
                    "DELETE FROM finance_transaction_tags "
                    "WHERE owner_id = ? AND transaction_id = ?",
                    (owner_id, transaction_id),
                )
                for tag_id in dict.fromkeys(tag_ids):
                    db.execute(
                        "INSERT INTO finance_transaction_tags"
                        "(owner_id, transaction_id, tag_id) VALUES(?, ?, ?)",
                        (owner_id, transaction_id, tag_id),
                    )
            if "splits" in patch:
                splits = patch["splits"] or []
                split_values = [int(item["amount_minor"]) for item in splits]
                validate_splits(int(row["amount_minor"]), split_values)
                db.execute(
                    "DELETE FROM finance_transaction_splits "
                    "WHERE owner_id = ? AND transaction_id = ?",
                    (owner_id, transaction_id),
                )
                for index, item in enumerate(splits):
                    category_id = str(item["category_id"])
                    self._validate_transaction_refs(
                        db,
                        owner_id,
                        row["budget_id"],
                        payee_id=None,
                        category_id=category_id,
                        tag_ids=[],
                        splits=[],
                    )
                    db.execute(
                        """
                        INSERT INTO finance_transaction_splits(
                            id, owner_id, transaction_id, category_id, amount_minor,
                            note, sort_order, created_at, updated_at
                        ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            _record_id("split"),
                            owner_id,
                            transaction_id,
                            category_id,
                            split_values[index],
                            _clean_note(item.get("note")),
                            index,
                            _now(),
                            _now(),
                        ),
                    )
            updated = self._get_transaction_row(db, owner_id, transaction_id)
            result = self._transaction_dict(db, updated)
        self._enqueue_transaction_sync(owner_id, result)
        return result

    def delete_transaction(self, user: AuthUser, transaction_id: str) -> bool:
        owner_id = _owner(user)
        deleted_snapshots: list[dict[str, Any]] = []
        with self.store.transaction() as db:
            row = self._get_transaction_row(db, owner_id, transaction_id)
            if row["reconciled"]:
                raise FinanceError(
                    "已对账交易需要先解锁",
                    code="transaction_reconciled",
                    status_code=409,
                )
            ids = [transaction_id]
            if row["transfer_group_id"]:
                peer_rows = db.execute(
                    "SELECT * FROM finance_transactions "
                    "WHERE owner_id = ? AND transfer_group_id = ?",
                    (owner_id, row["transfer_group_id"]),
                ).fetchall()
                ids = [item["id"] for item in peer_rows]
            for item_id in ids:
                snapshot_row = self._get_transaction_row(db, owner_id, item_id)
                deleted_snapshots.append(self._transaction_dict(db, snapshot_row))
            placeholders = ",".join("?" for _ in ids)
            cursor = db.execute(
                f"UPDATE finance_transactions SET deleted_at = ?, updated_at = ?, "
                f"revision = revision + 1 WHERE owner_id = ? AND id IN ({placeholders})",
                (_now(), _now(), owner_id, *ids),
            )
        for snapshot in deleted_snapshots:
            self._enqueue_transaction_sync(owner_id, snapshot, deleted=True)
        return cursor.rowcount > 0

    def create_transfer(
        self,
        user: AuthUser,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        budget_id = str(payload.get("budget_id") or "")
        from_account_id = str(payload.get("from_account_id") or "")
        to_account_id = str(payload.get("to_account_id") or "")
        if not from_account_id or not to_account_id or from_account_id == to_account_id:
            raise FinanceError(
                "转出和转入账户必须不同",
                code="invalid_transfer_accounts",
                status_code=422,
            )
        from app.finance.models import to_minor

        amount_minor = abs(to_minor(payload.get("amount"), 2))
        if amount_minor == 0:
            raise FinanceError("转账金额不能为 0", code="invalid_amount", status_code=422)
        occurred_on = str(payload.get("occurred_on") or "")
        try:
            datetime.fromisoformat(occurred_on)
        except ValueError as exc:
            raise FinanceError("日期格式应为 YYYY-MM-DD", code="invalid_date") from exc
        transfer_group_id = _record_id("transfer")
        out_id = _record_id("transaction")
        in_id = _record_id("transaction")
        note = _clean_note(payload.get("note"))
        with self.store.transaction() as db:
            self._assert_budget(db, owner_id, budget_id)
            accounts = {
                row["id"]
                for row in db.execute(
                    "SELECT id FROM finance_accounts "
                    "WHERE owner_id = ? AND budget_id = ? AND deleted_at IS NULL "
                    "AND id IN (?, ?)",
                    (owner_id, budget_id, from_account_id, to_account_id),
                ).fetchall()
            }
            if accounts != {from_account_id, to_account_id}:
                raise FinanceError("转账账户不存在", code="account_not_found", status_code=404)
            timestamp = _now()
            for transaction_id, account_id, signed_minor, peer_id in (
                (out_id, from_account_id, -amount_minor, in_id),
                (in_id, to_account_id, amount_minor, out_id),
            ):
                db.execute(
                    """
                    INSERT INTO finance_transactions(
                        id, owner_id, budget_id, account_id, occurred_on, amount_minor,
                        currency_decimals, note, cleared, transfer_group_id,
                        transfer_peer_id, created_at, updated_at
                    ) VALUES(?, ?, ?, ?, ?, ?, 2, ?, 1, ?, ?, ?, ?)
                    """,
                    (
                        transaction_id,
                        owner_id,
                        budget_id,
                        account_id,
                        occurred_on,
                        signed_minor,
                        note,
                        transfer_group_id,
                        None,
                        timestamp,
                        timestamp,
                    ),
                )
            db.execute(
                "UPDATE finance_transactions SET transfer_peer_id = ? "
                "WHERE id = ? AND owner_id = ?",
                (in_id, out_id, owner_id),
            )
            db.execute(
                "UPDATE finance_transactions SET transfer_peer_id = ? "
                "WHERE id = ? AND owner_id = ?",
                (out_id, in_id, owner_id),
            )
            rows = [
                self._get_transaction_row(db, owner_id, item_id)
                for item_id in (out_id, in_id)
            ]
            transactions = [self._transaction_dict(db, row) for row in rows]
        for transaction in transactions:
            self._enqueue_transaction_sync(owner_id, transaction)
        return {"transactions": transactions}

    def lock_reconciliation(
        self,
        user: AuthUser,
        account_id: str,
        statement_balance: str | int | float,
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        account = self.get_account(user, account_id)
        from app.finance.models import to_minor

        statement_minor = to_minor(statement_balance, 2)
        target_minor = statement_minor - int(account["opening_balance_minor"])
        with self.store.transaction() as db:
            cleared_minor = int(
                db.execute(
                    "SELECT COALESCE(SUM(amount_minor), 0) "
                    "FROM finance_transactions WHERE owner_id = ? AND account_id = ? "
                    "AND cleared = 1 AND deleted_at IS NULL",
                    (owner_id, account_id),
                ).fetchone()[0]
            )
            if cleared_minor != target_minor:
                raise FinanceError(
                    f"对账差额为 {_money_text(target_minor - cleared_minor)}",
                    code="reconciliation_difference",
                    status_code=409,
                )
            db.execute(
                "UPDATE finance_transactions SET reconciled = 1, updated_at = ?, "
                "revision = revision + 1 WHERE owner_id = ? AND account_id = ? "
                "AND cleared = 1 AND deleted_at IS NULL",
                (_now(), owner_id, account_id),
            )
            db.execute(
                "UPDATE finance_accounts SET last_reconciled_on = ?, "
                "last_reconciled_minor = ?, updated_at = ?, revision = revision + 1 "
                "WHERE id = ? AND owner_id = ?",
                (
                    datetime.now(timezone.utc).date().isoformat(),
                    statement_minor,
                    _now(),
                    account_id,
                    owner_id,
                ),
            )
        return {
            "account_id": account_id,
            "reconciled": True,
            "statement_balance_minor": statement_minor,
        }

    def unlock_transaction(
        self,
        user: AuthUser,
        transaction_id: str,
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        with self.store.transaction() as db:
            self._get_transaction_row(db, owner_id, transaction_id)
            db.execute(
                "UPDATE finance_transactions SET reconciled = 0, updated_at = ?, "
                "revision = revision + 1 WHERE id = ? AND owner_id = ?",
                (_now(), transaction_id, owner_id),
            )
            row = self._get_transaction_row(db, owner_id, transaction_id)
            return self._transaction_dict(db, row)

    def overview(
        self,
        user: AuthUser,
        month: str | None = None,
        budget_id: str | None = None,
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        self.ensure_migrated_for_owner(owner_id)
        month_value = month or datetime.now().strftime("%Y-%m")
        with self.store.transaction() as db:
            budget_filter = " AND budget_id = ?" if budget_id else ""
            values: list[Any] = [owner_id, f"{month_value}-%"]
            if budget_id:
                values.append(budget_id)
            row = db.execute(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN amount_minor > 0 THEN amount_minor ELSE 0 END), 0),
                    COALESCE(SUM(CASE WHEN amount_minor < 0 THEN -amount_minor ELSE 0 END), 0),
                    COUNT(*)
                FROM finance_transactions
                WHERE owner_id = ? AND occurred_on LIKE ?
                  AND deleted_at IS NULL AND parent_id IS NULL
                """ + budget_filter,
                values,
            ).fetchone()
            budget_values: list[Any] = [owner_id, month_value]
            budget_filter = " AND budget_id = ?" if budget_id else ""
            if budget_id:
                budget_values.append(budget_id)
            budget = db.execute(
                """
                SELECT COALESCE(SUM(amount_minor), 0)
                FROM finance_budget_allocations
                WHERE owner_id = ? AND month = ?
                """ + budget_filter,
                budget_values,
            ).fetchone()[0]
        income_minor = int(row[0])
        expense_minor = int(row[1])
        return {
            "month": month_value,
            "income": round(income_minor / 100, 2),
            "expense": round(expense_minor / 100, 2),
            "balance": round((income_minor - expense_minor) / 100, 2),
            "budget_minor": int(budget),
            "budget_remaining_minor": int(budget) - expense_minor,
            "transaction_count": int(row[2]),
        }

    def legacy_finance(
        self,
        user: AuthUser,
        month: str | None = None,
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        self.ensure_migrated_for_owner(owner_id)
        month_value = month or datetime.now().strftime("%Y-%m")
        with self.store.transaction() as db:
            rows = [
                dict(row)
                for row in db.execute(
                    """
                    SELECT t.id, t.occurred_on, t.amount_minor, t.note,
                           COALESCE(c.name, '其他') AS category
                    FROM finance_transactions t
                    LEFT JOIN finance_categories c ON c.id = t.category_id
                    WHERE t.owner_id = ? AND t.occurred_on LIKE ?
                      AND t.deleted_at IS NULL AND t.parent_id IS NULL
                    ORDER BY t.occurred_on DESC, t.created_at DESC, t.id DESC
                    LIMIT 300
                    """,
                    (owner_id, f"{month_value}-%"),
                ).fetchall()
            ]
            budget_minor = int(
                db.execute(
                    """
                    SELECT COALESCE(SUM(amount_minor), 0)
                    FROM finance_budget_allocations
                    WHERE owner_id = ? AND month = ?
                    """,
                    (owner_id, month_value),
                ).fetchone()[0]
            )

        items: list[dict[str, Any]] = []
        category_totals: dict[str, int] = {}
        income_minor = 0
        expense_minor = 0
        for row in rows:
            amount_minor = int(row["amount_minor"])
            kind = "income" if amount_minor > 0 else "expense"
            if amount_minor > 0:
                income_minor += amount_minor
            else:
                expense_minor += -amount_minor
                category_totals[row["category"]] = (
                    category_totals.get(row["category"], 0) - amount_minor
                )
            items.append(
                {
                    "id": row["id"],
                    "occurred_on": row["occurred_on"],
                    "kind": kind,
                    "amount": round(abs(amount_minor) / 100, 2),
                    "category": row["category"],
                    "note": row["note"],
                }
            )

        return {
            "month": month_value,
            "items": items,
            "income": round(income_minor / 100, 2),
            "expense": round(expense_minor / 100, 2),
            "balance": round((income_minor - expense_minor) / 100, 2),
            "monthly_limit": round(budget_minor / 100, 2) if budget_minor else None,
            "budget_remaining": (
                round((budget_minor - expense_minor) / 100, 2)
                if budget_minor
                else None
            ),
            "category_totals": [
                {"category": category, "amount": round(amount / 100, 2)}
                for category, amount in sorted(
                    category_totals.items(),
                    key=lambda item: item[1],
                    reverse=True,
                )
            ],
        }

    @staticmethod
    def _rule_dict(row: Any) -> dict[str, Any]:
        return {
            "id": row["id"],
            "budget_id": row["budget_id"],
            "name": row["name"],
            "match_mode": row["match_mode"],
            "conditions": json.loads(row["conditions_json"] or "[]"),
            "actions": json.loads(row["actions_json"] or "[]"),
            "position": row["position"],
            "enabled": bool(row["enabled"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "revision": row["revision"],
        }

    @staticmethod
    def _schedule_dict(row: Any) -> dict[str, Any]:
        amount_minor = row["amount_minor"]
        return {
            "id": row["id"],
            "budget_id": row["budget_id"],
            "account_id": row["account_id"],
            "name": row["name"],
            "next_on": row["next_on"],
            "frequency": json.loads(row["frequency_json"] or "{}"),
            "template": json.loads(row["template_json"] or "{}"),
            "amount_minor": amount_minor,
            "amount": _money_text(amount_minor) if amount_minor is not None else None,
            "enabled": bool(row["enabled"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "revision": row["revision"],
        }

    @staticmethod
    def _validate_rule_payload(payload: dict[str, Any]) -> tuple[list[Any], list[Any]]:
        conditions = payload.get("conditions") or []
        actions = payload.get("actions") or []
        if not isinstance(conditions, list) or not conditions:
            raise FinanceError("规则至少需要一个条件", code="invalid_rule", status_code=422)
        if not isinstance(actions, list) or not actions:
            raise FinanceError("规则至少需要一个动作", code="invalid_rule", status_code=422)
        evaluate_rule(
            {
                "match": payload.get("match_mode") or "all",
                "conditions": conditions,
            },
            {},
        )
        return conditions, actions

    def create_rule(self, user: AuthUser, payload: dict[str, Any]) -> dict[str, Any]:
        owner_id = _owner(user)
        budget_id = str(payload.get("budget_id") or "")
        conditions, actions = self._validate_rule_payload(payload)
        match_mode = str(payload.get("match_mode") or "all")
        if match_mode not in {"all", "any"}:
            raise FinanceError("规则匹配方式无效", code="invalid_rule", status_code=422)
        rule_id = _record_id("rule")
        timestamp = _now()
        with self.store.transaction() as db:
            self._assert_budget(db, owner_id, budget_id)
            for action in actions:
                if not isinstance(action, dict):
                    continue
                field = str(action.get("field") or "")
                value = str(action.get("value") or "")
                if field == "category_id" and value:
                    exists = db.execute(
                        "SELECT 1 FROM finance_categories "
                        "WHERE id = ? AND owner_id = ? AND budget_id = ? "
                        "AND deleted_at IS NULL",
                        (value, owner_id, budget_id),
                    ).fetchone()
                    if not exists:
                        raise FinanceError(
                            "规则动作引用的分类不存在",
                            code="category_not_found",
                            status_code=404,
                        )
                if field == "payee_id" and value:
                    exists = db.execute(
                        "SELECT 1 FROM finance_payees "
                        "WHERE id = ? AND owner_id = ? AND budget_id = ? "
                        "AND deleted_at IS NULL",
                        (value, owner_id, budget_id),
                    ).fetchone()
                    if not exists:
                        raise FinanceError(
                            "规则动作引用的收款方不存在",
                            code="payee_not_found",
                            status_code=404,
                        )
            db.execute(
                """
                INSERT INTO finance_rules(
                    id, owner_id, budget_id, name, match_mode,
                    conditions_json, actions_json, position,
                    enabled, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rule_id,
                    owner_id,
                    budget_id,
                    _clean_name(payload.get("name"), "规则名称"),
                    match_mode,
                    json.dumps(conditions, ensure_ascii=False),
                    json.dumps(actions, ensure_ascii=False),
                    int(payload.get("position") or 0),
                    int(bool(payload.get("enabled", True))),
                    timestamp,
                    timestamp,
                ),
            )
            row = db.execute(
                "SELECT * FROM finance_rules WHERE id = ?", (rule_id,)
            ).fetchone()
        return self._rule_dict(row)

    def list_rules(
        self,
        user: AuthUser,
        budget_id: str,
    ) -> dict[str, Any]:
        with self.store.transaction() as db:
            rows = db.execute(
                "SELECT * FROM finance_rules WHERE owner_id = ? AND budget_id = ? "
                "AND deleted_at IS NULL ORDER BY position, created_at, id",
                (_owner(user), budget_id),
            ).fetchall()
        return {"items": [self._rule_dict(row) for row in rows]}

    def get_rule(self, user: AuthUser, rule_id: str) -> dict[str, Any]:
        with self.store.transaction() as db:
            row = db.execute(
                "SELECT * FROM finance_rules WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NULL",
                (rule_id, _owner(user)),
            ).fetchone()
        if row is None:
            raise FinanceError("规则不存在", code="rule_not_found", status_code=404)
        return self._rule_dict(row)

    def test_rule(
        self,
        user: AuthUser,
        rule_id: str,
        transaction: dict[str, Any],
    ) -> dict[str, Any]:
        rule = self.get_rule(user, rule_id)
        payload = {
            "match": rule["match_mode"],
            "conditions": rule["conditions"],
            "actions": rule["actions"],
        }
        matched = evaluate_rule(payload, transaction)
        return {
            "matched": matched,
            "result": apply_rule(payload, transaction) if matched else None,
        }

    def apply_rule_to_transaction(
        self,
        user: AuthUser,
        rule_id: str,
        transaction_id: str,
    ) -> dict[str, Any]:
        rule = self.get_rule(user, rule_id)
        transaction = self.get_transaction(user, transaction_id)
        payload = {
            "match": rule["match_mode"],
            "conditions": rule["conditions"],
            "actions": rule["actions"],
        }
        if not evaluate_rule(
            payload,
            {
                **transaction,
                "payee": transaction.get("payee_name") or "",
                "category": transaction.get("category_name") or "",
            },
        ):
            return {"matched": False, "transaction": transaction}
        result = apply_rule(
            payload,
            {
                **transaction,
                "payee": transaction.get("payee_name") or "",
                "category": transaction.get("category_name") or "",
            },
        )
        patch = {
            key: result[key]
            for key in ("payee_id", "category_id", "note", "cleared")
            if key in result
        }
        updated = self.update_transaction(user, transaction_id, patch)
        return {"matched": True, "transaction": updated}

    def delete_rule(self, user: AuthUser, rule_id: str) -> bool:
        with self.store.transaction() as db:
            cursor = db.execute(
                "UPDATE finance_rules SET deleted_at = ?, updated_at = ?, "
                "revision = revision + 1 WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NULL",
                (_now(), _now(), rule_id, _owner(user)),
            )
        return cursor.rowcount > 0

    def create_schedule(
        self,
        user: AuthUser,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        budget_id = str(payload.get("budget_id") or "")
        account_id = str(payload.get("account_id") or "")
        next_on = str(payload.get("next_on") or "")
        frequency = payload.get("frequency") or {}
        if not isinstance(frequency, dict):
            raise FinanceError("定时频率格式无效", code="invalid_schedule", status_code=422)
        next_occurrence(next_on, frequency, next_on)
        template = payload.get("template") or {}
        if not isinstance(template, dict):
            raise FinanceError("定时交易模板无效", code="invalid_schedule", status_code=422)
        from app.finance.models import to_minor

        amount_minor = (
            to_minor(template.get("amount"), 2)
            if template.get("amount") not in (None, "")
            else None
        )
        schedule_id = _record_id("schedule")
        timestamp = _now()
        with self.store.transaction() as db:
            self._assert_budget(db, owner_id, budget_id)
            account = db.execute(
                "SELECT 1 FROM finance_accounts WHERE id = ? AND owner_id = ? "
                "AND budget_id = ? AND deleted_at IS NULL",
                (account_id, owner_id, budget_id),
            ).fetchone()
            if not account:
                raise FinanceError("定时交易账户不存在", code="account_not_found", status_code=404)
            for field, table, code, label in (
                ("category_id", "finance_categories", "category_not_found", "分类"),
                ("payee_id", "finance_payees", "payee_not_found", "收款方"),
            ):
                value = template.get(field)
                if not value:
                    continue
                exists = db.execute(
                    f"SELECT 1 FROM {table} WHERE id = ? AND owner_id = ? "
                    "AND budget_id = ? AND deleted_at IS NULL",
                    (str(value), owner_id, budget_id),
                ).fetchone()
                if not exists:
                    raise FinanceError(
                        f"定时交易引用的{label}不存在",
                        code=code,
                        status_code=404,
                    )
            db.execute(
                """
                INSERT INTO finance_schedules(
                    id, owner_id, budget_id, account_id, name, next_on,
                    frequency_json, template_json, amount_minor, enabled,
                    created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    schedule_id,
                    owner_id,
                    budget_id,
                    account_id,
                    _clean_name(payload.get("name"), "定时交易名称"),
                    next_on,
                    json.dumps(frequency, ensure_ascii=False),
                    json.dumps(template, ensure_ascii=False),
                    amount_minor,
                    int(bool(payload.get("enabled", True))),
                    timestamp,
                    timestamp,
                ),
            )
            row = db.execute(
                "SELECT * FROM finance_schedules WHERE id = ?", (schedule_id,)
            ).fetchone()
        return self._schedule_dict(row)

    def list_schedules(
        self,
        user: AuthUser,
        budget_id: str,
    ) -> dict[str, Any]:
        with self.store.transaction() as db:
            rows = db.execute(
                "SELECT * FROM finance_schedules WHERE owner_id = ? AND budget_id = ? "
                "AND deleted_at IS NULL ORDER BY next_on, name, id",
                (_owner(user), budget_id),
            ).fetchall()
        return {"items": [self._schedule_dict(row) for row in rows]}

    def delete_schedule(self, user: AuthUser, schedule_id: str) -> bool:
        with self.store.transaction() as db:
            cursor = db.execute(
                "UPDATE finance_schedules SET deleted_at = ?, updated_at = ?, "
                "revision = revision + 1 WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NULL",
                (_now(), _now(), schedule_id, _owner(user)),
            )
        return cursor.rowcount > 0

    def post_schedule(
        self,
        user: AuthUser,
        schedule_id: str,
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        with self.store.transaction() as db:
            schedule = db.execute(
                "SELECT * FROM finance_schedules WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NULL",
                (schedule_id, owner_id),
            ).fetchone()
            if schedule is None:
                raise FinanceError(
                    "定时交易不存在",
                    code="schedule_not_found",
                    status_code=404,
                )
            template = json.loads(schedule["template_json"] or "{}")
            amount_minor = schedule["amount_minor"]
            if amount_minor is None:
                amount_minor = template.get("amount_minor")
            if amount_minor is None:
                from app.finance.models import to_minor

                amount_minor = to_minor(template.get("amount"), 2)
            payload = TransactionCreate(
                budget_id=schedule["budget_id"],
                account_id=schedule["account_id"],
                occurred_on=schedule["next_on"],
                amount=_money_text(int(amount_minor)),
                category_id=template.get("category_id"),
                payee_id=template.get("payee_id"),
                note=template.get("note") or schedule["name"],
            )
            transaction_id = _record_id("transaction")
            account = db.execute(
                "SELECT 1 FROM finance_accounts WHERE id = ? AND owner_id = ? "
                "AND budget_id = ? AND deleted_at IS NULL",
                (payload.account_id, owner_id, payload.budget_id),
            ).fetchone()
            if not account:
                raise FinanceError("定时交易账户不存在", code="account_not_found", status_code=404)
            self._validate_transaction_refs(
                db,
                owner_id,
                payload.budget_id,
                payee_id=payload.payee_id,
                category_id=payload.category_id,
                tag_ids=[],
                splits=[],
            )
            self._insert_transaction(
                db,
                owner_id=owner_id,
                payload=payload,
                transaction_id=transaction_id,
            )
            frequency = json.loads(schedule["frequency_json"] or "{}")
            from datetime import date, timedelta

            next_on = next_occurrence(
                schedule["next_on"],
                frequency,
                date.fromisoformat(schedule["next_on"]) + timedelta(days=1),
            )
            db.execute(
                "UPDATE finance_schedules SET next_on = ?, updated_at = ?, "
                "revision = revision + 1 WHERE id = ? AND owner_id = ?",
                (next_on.isoformat() if next_on else schedule["next_on"], _now(), schedule_id, owner_id),
            )
            row = self._get_transaction_row(db, owner_id, transaction_id)
            result = self._transaction_dict(db, row)
        self._enqueue_transaction_sync(owner_id, result)
        return {"transaction": result, "next_on": next_on.isoformat() if next_on else None}

    def preview_import(
        self,
        user: AuthUser,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        budget_id = str(payload.get("budget_id") or "")
        account_id = str(payload.get("account_id") or "")
        file_format = str(payload.get("format") or "csv").lower()
        try:
            content = base64.b64decode(
                str(payload.get("content_base64") or ""),
                validate=True,
            )
        except (ValueError, TypeError) as exc:
            raise FinanceError("导入文件编码无效", code="invalid_import_encoding") from exc
        if not content or len(content) > 25 * 1024 * 1024:
            raise FinanceError(
                "导入文件应为 1 字节至 25 MB",
                code="invalid_import_size",
                status_code=413,
            )
        if file_format == "csv":
            mapping_payload = payload.get("mapping") or {}
            mapping = CsvMapping(
                date=str(mapping_payload.get("date") or ""),
                amount=str(mapping_payload.get("amount") or ""),
                payee=str(mapping_payload.get("payee") or ""),
                memo=str(mapping_payload.get("memo") or ""),
                external_id=str(mapping_payload.get("external_id") or ""),
            )
            parsed = parse_csv_transactions(content, mapping)
        elif file_format in {"ofx", "qfx"}:
            parsed = parse_ofx_transactions(content)
            mapping_payload = {}
        elif file_format == "qif":
            parsed = parse_qif_transactions(content)
            mapping_payload = {}
        else:
            raise FinanceError("不支持的导入格式", code="invalid_import_format")

        with self.store.transaction() as db:
            self._assert_budget(db, owner_id, budget_id)
            account = db.execute(
                "SELECT 1 FROM finance_accounts WHERE id = ? AND owner_id = ? "
                "AND budget_id = ? AND deleted_at IS NULL",
                (account_id, owner_id, budget_id),
            ).fetchone()
            if not account:
                raise FinanceError("导入账户不存在", code="account_not_found", status_code=404)
            existing_ids = {
                row[0]
                for row in db.execute(
                    "SELECT imported_id FROM finance_transactions "
                    "WHERE owner_id = ? AND account_id = ? AND imported_id != '' "
                    "AND deleted_at IS NULL",
                    (owner_id, account_id),
                ).fetchall()
            }
            session_id = _record_id("import")
            preview_rows = []
            duplicate_count = 0
            for item in parsed:
                duplicate = bool(item.external_id and item.external_id in existing_ids)
                if duplicate:
                    duplicate_count += 1
                preview_rows.append(
                    {
                        **item.as_dict(),
                        "fingerprint": item.fingerprint(),
                        "status": "duplicate" if duplicate else "new",
                    }
                )
            timestamp = _now()
            db.execute(
                """
                INSERT INTO finance_import_sessions(
                    id, owner_id, budget_id, account_id, format, filename,
                    status, mapping_json, preview_json, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, 'preview', ?, ?, ?, ?)
                """,
                (
                    session_id,
                    owner_id,
                    budget_id,
                    account_id,
                    file_format,
                    str(payload.get("filename") or "")[:200],
                    json.dumps(mapping_payload, ensure_ascii=False),
                    json.dumps(preview_rows, ensure_ascii=False),
                    timestamp,
                    timestamp,
                ),
            )
        return {
            "session_id": session_id,
            "summary": {
                "total": len(preview_rows),
                "new": len(preview_rows) - duplicate_count,
                "duplicate": duplicate_count,
            },
            "items": preview_rows[:500],
        }

    def commit_import(
        self,
        user: AuthUser,
        session_id: str,
        include_duplicates: bool = False,
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        with self.store.transaction() as db:
            session = db.execute(
                "SELECT * FROM finance_import_sessions "
                "WHERE id = ? AND owner_id = ?",
                (session_id, owner_id),
            ).fetchone()
            if session is None:
                raise FinanceError("导入会话不存在", code="import_not_found", status_code=404)
            if session["status"] != "preview":
                raise FinanceError("导入会话已经处理", code="import_already_committed", status_code=409)
            rows = json.loads(session["preview_json"] or "[]")
            existing_ids = {
                row[0]
                for row in db.execute(
                    "SELECT imported_id FROM finance_transactions "
                    "WHERE owner_id = ? AND account_id = ? AND imported_id != '' "
                    "AND deleted_at IS NULL",
                    (owner_id, session["account_id"]),
                ).fetchall()
            }
            imported = 0
            skipped = 0
            payees: dict[str, str] = {}
            timestamp = _now()
            for index, item in enumerate(rows):
                external_id = str(item.get("external_id") or "")
                if (
                    not include_duplicates
                    and external_id
                    and external_id in existing_ids
                ):
                    skipped += 1
                    continue
                payee_name = str(item.get("payee") or "")[:120]
                payee_id = None
                if payee_name:
                    payee_id = payees.get(payee_name)
                    if payee_id is None:
                        existing_payee = db.execute(
                            "SELECT id FROM finance_payees WHERE owner_id = ? "
                            "AND budget_id = ? AND name = ? AND deleted_at IS NULL",
                            (owner_id, session["budget_id"], payee_name),
                        ).fetchone()
                        if existing_payee:
                            payee_id = existing_payee["id"]
                        else:
                            payee_id = _record_id("payee")
                            db.execute(
                                """
                                INSERT INTO finance_payees(
                                    id, owner_id, budget_id, name, note, location,
                                    created_at, updated_at
                                ) VALUES(?, ?, ?, ?, '', '', ?, ?)
                                """,
                                (
                                    payee_id,
                                    owner_id,
                                    session["budget_id"],
                                    payee_name,
                                    timestamp,
                                    timestamp,
                                ),
                            )
                        payees[payee_name] = payee_id
                transaction_id = _record_id("transaction")
                db.execute(
                    """
                    INSERT INTO finance_transactions(
                        id, owner_id, budget_id, account_id, occurred_on,
                        amount_minor, currency_decimals, payee_id, imported_payee,
                        note, imported_id, sort_order, created_at, updated_at
                    ) VALUES(?, ?, ?, ?, ?, ?, 2, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        transaction_id,
                        owner_id,
                        session["budget_id"],
                        session["account_id"],
                        item["occurred_on"],
                        int(item["amount_minor"]),
                        payee_id,
                        payee_name,
                        str(item.get("memo") or "")[:1000],
                        external_id,
                        index,
                        timestamp,
                        timestamp,
                    ),
                )
                db.execute(
                    """
                    INSERT OR IGNORE INTO finance_import_mappings(
                        id, owner_id, session_id, transaction_id,
                        external_id, fingerprint, created_at
                    ) VALUES(?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        _record_id("import-map"),
                        owner_id,
                        session_id,
                        transaction_id,
                        external_id,
                        str(item.get("fingerprint") or ""),
                        timestamp,
                    ),
                )
                imported += 1
            db.execute(
                "UPDATE finance_import_sessions SET status = 'committed', "
                "updated_at = ? WHERE id = ? AND owner_id = ?",
                (_now(), session_id, owner_id),
            )
        return {"imported": imported, "skipped": skipped, "session_id": session_id}

    def export_backup(self, user: AuthUser) -> dict[str, Any]:
        return create_finance_backup(self.store, _owner(user))

    def restore_backup(
        self,
        user: AuthUser,
        backup: dict[str, Any],
    ) -> dict[str, Any]:
        return restore_finance_backup(self.store, _owner(user), backup)

    def export_transactions_csv(
        self,
        user: AuthUser,
        budget_id: str | None = None,
    ) -> str:
        owner_id = _owner(user)
        clauses = ["t.owner_id = ?", "t.deleted_at IS NULL", "t.parent_id IS NULL"]
        values: list[Any] = [owner_id]
        if budget_id:
            clauses.append("t.budget_id = ?")
            values.append(budget_id)
        with self.store.transaction() as db:
            rows = db.execute(
                f"""
                SELECT t.id, t.occurred_on, a.name AS account, p.name AS payee,
                       c.name AS category, t.amount_minor, t.note,
                       t.cleared, t.reconciled, t.transfer_group_id
                FROM finance_transactions t
                JOIN finance_accounts a ON a.id = t.account_id
                LEFT JOIN finance_payees p ON p.id = t.payee_id
                LEFT JOIN finance_categories c ON c.id = t.category_id
                WHERE {' AND '.join(clauses)}
                ORDER BY t.occurred_on, t.created_at, t.id
                """,
                values,
            ).fetchall()
        items = []
        for row in rows:
            amount_minor = int(row["amount_minor"])
            items.append(
                {
                    "日期": row["occurred_on"],
                    "账户": row["account"],
                    "收款方": row["payee"] or "",
                    "分类": row["category"] or "",
                    "金额": _money_text(amount_minor),
                    "备注": row["note"],
                    "已清算": "是" if row["cleared"] else "否",
                    "已对账": "是" if row["reconciled"] else "否",
                    "转账组": row["transfer_group_id"] or "",
                    "ID": row["id"],
                }
            )
        return finance_csv(items)

    @staticmethod
    def _report_dict(row: Any) -> dict[str, Any]:
        return {
            "id": row["id"],
            "budget_id": row["budget_id"],
            "name": row["name"],
            "report_type": row["report_type"],
            "config": json.loads(row["config_json"] or "{}"),
            "position": row["position"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "revision": row["revision"],
        }

    def create_report(
        self,
        user: AuthUser,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        budget_id = str(payload.get("budget_id") or "")
        report_type = str(payload.get("report_type") or "")
        if report_type not in {"cash_flow", "spending", "net_worth", "custom"}:
            raise FinanceError("报表类型无效", code="invalid_report_type", status_code=422)
        report_id = _record_id("report")
        timestamp = _now()
        with self.store.transaction() as db:
            self._assert_budget(db, owner_id, budget_id)
            db.execute(
                """
                INSERT INTO finance_reports(
                    id, owner_id, budget_id, name, report_type, config_json,
                    position, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report_id,
                    owner_id,
                    budget_id,
                    _clean_name(payload.get("name"), "报表名称"),
                    report_type,
                    json.dumps(payload.get("config") or {}, ensure_ascii=False),
                    int(payload.get("position") or 0),
                    timestamp,
                    timestamp,
                ),
            )
            row = db.execute(
                "SELECT * FROM finance_reports WHERE id = ?", (report_id,)
            ).fetchone()
        return self._report_dict(row)

    def list_reports(
        self,
        user: AuthUser,
        budget_id: str,
    ) -> dict[str, Any]:
        with self.store.transaction() as db:
            rows = db.execute(
                "SELECT * FROM finance_reports WHERE owner_id = ? AND budget_id = ? "
                "AND deleted_at IS NULL ORDER BY position, created_at, id",
                (_owner(user), budget_id),
            ).fetchall()
        return {"items": [self._report_dict(row) for row in rows]}

    def delete_report(self, user: AuthUser, report_id: str) -> bool:
        with self.store.transaction() as db:
            cursor = db.execute(
                "UPDATE finance_reports SET deleted_at = ?, updated_at = ?, "
                "revision = revision + 1 WHERE id = ? AND owner_id = ? "
                "AND deleted_at IS NULL",
                (_now(), _now(), report_id, _owner(user)),
            )
        return cursor.rowcount > 0

    def report_summary(
        self,
        user: AuthUser,
        budget_id: str,
        start_on: str,
        end_on: str,
        group_by: str = "category",
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        with self.store.transaction() as db:
            self._assert_budget(db, owner_id, budget_id)
            transaction_rows = [
                dict(row)
                for row in db.execute(
                    """
                    SELECT t.*, c.name AS category, cg.name AS category_group,
                           p.name AS payee
                    FROM finance_transactions t
                    LEFT JOIN finance_categories c ON c.id = t.category_id
                    LEFT JOIN finance_category_groups cg ON cg.id = c.group_id
                    LEFT JOIN finance_payees p ON p.id = t.payee_id
                    WHERE t.owner_id = ? AND t.budget_id = ?
                      AND t.deleted_at IS NULL AND t.parent_id IS NULL
                      AND t.occurred_on <= ?
                    """,
                    (owner_id, budget_id, end_on),
                ).fetchall()
            ]
            account_rows = [
                dict(row)
                for row in db.execute(
                    "SELECT * FROM finance_accounts "
                    "WHERE owner_id = ? AND budget_id = ? AND deleted_at IS NULL",
                    (owner_id, budget_id),
                ).fetchall()
            ]
        cash_flow = report_cash_flow(transaction_rows, start_on, end_on, "month")
        spending = report_spending(
            transaction_rows,
            {"start_on": start_on, "end_on": end_on},
            group_by,
        )
        net_worth = report_net_worth(transaction_rows, account_rows, end_on)
        return {
            "cash_flow": [
                {
                    "period": item.period,
                    "income_minor": item.income_minor,
                    "expense_minor": item.expense_minor,
                    "net_minor": item.net_minor,
                }
                for item in cash_flow
            ],
            "spending": [
                {"key": item.key, "amount_minor": item.amount_minor}
                for item in spending
            ],
            "net_worth": [
                {
                    "date": item.date.isoformat(),
                    "balance_minor": item.balance_minor,
                }
                for item in net_worth
            ],
        }

    def bank_providers(self, user: AuthUser) -> dict[str, Any]:
        owner_id = _owner(user)
        with self.store.transaction() as db:
            configured = {
                row["provider"]: row
                for row in db.execute(
                    "SELECT provider, status, last_synced_at "
                    "FROM finance_bank_connections WHERE owner_id = ?",
                    (owner_id,),
                ).fetchall()
            }
        items = []
        for provider_id, provider in PROVIDERS.items():
            row = configured.get(provider_id)
            items.append(
                {
                    "id": provider_id,
                    "label": provider.label,
                    "status": row["status"] if row else "not_configured",
                    "last_synced_at": row["last_synced_at"] if row else None,
                }
            )
        return {"items": items}

    def sync_bank_provider(
        self,
        user: AuthUser,
        provider_name: str,
        budget_id: str,
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        provider_by_name(provider_name)
        with self.store.transaction() as db:
            self._assert_budget(db, owner_id, budget_id)
            connection = db.execute(
                "SELECT * FROM finance_bank_connections "
                "WHERE owner_id = ? AND budget_id = ? AND provider = ? "
                "AND status = 'configured' "
                "ORDER BY created_at DESC LIMIT 1",
                (owner_id, budget_id, provider_name),
            ).fetchone()
        if connection is None:
            return {
                "provider": provider_name,
                "status": "not_configured",
                "imported": 0,
            }
        return {
            "provider": provider_name,
            "status": "configuration_requires_job",
            "imported": 0,
        }

    def set_budget_allocation(
        self,
        user: AuthUser,
        budget_id: str,
        month: str,
        category_id: str,
        amount: str | int | float,
    ) -> dict[str, Any]:
        from app.finance.models import to_minor

        if len(month) != 7:
            raise FinanceError("月份格式应为 YYYY-MM", code="invalid_month", status_code=422)
        amount_minor = to_minor(amount, 2)
        owner_id = _owner(user)
        timestamp = _now()
        with self.store.transaction() as db:
            self._assert_budget(db, owner_id, budget_id)
            category = db.execute(
                "SELECT 1 FROM finance_categories WHERE id = ? AND owner_id = ? "
                "AND budget_id = ? AND deleted_at IS NULL",
                (category_id, owner_id, budget_id),
            ).fetchone()
            if not category:
                raise FinanceError("分类不存在", code="category_not_found", status_code=404)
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
                    _stable_id(
                        "finance-allocation",
                        owner_id,
                        budget_id,
                        category_id,
                        month,
                    ),
                    owner_id,
                    budget_id,
                    category_id,
                    month,
                    amount_minor,
                    timestamp,
                    timestamp,
                ),
            )
        return {
            "budget_id": budget_id,
            "category_id": category_id,
            "month": month,
            "budgeted_minor": amount_minor,
            "budgeted": _money_text(amount_minor),
        }

    def budget_month(
        self,
        user: AuthUser,
        budget_id: str,
        month: str,
    ) -> dict[str, Any]:
        owner_id = _owner(user)
        with self.store.transaction() as db:
            budget = self._assert_budget(db, owner_id, budget_id)
            categories = [
                dict(row)
                for row in db.execute(
                    """
                    SELECT c.id AS category_id, c.name AS category_name,
                           c.group_id, g.name AS group_name, g.kind, g.position,
                           c.rollover,
                           COALESCE(a.amount_minor, 0) AS budgeted_minor,
                           COALESCE(co.amount_minor, 0) AS carryover_minor
                    FROM finance_categories c
                    JOIN finance_category_groups g ON g.id = c.group_id
                    LEFT JOIN finance_budget_allocations a
                      ON a.owner_id = c.owner_id AND a.budget_id = c.budget_id
                     AND a.category_id = c.id AND a.month = ?
                    LEFT JOIN finance_budget_carryovers co
                      ON co.owner_id = c.owner_id AND co.budget_id = c.budget_id
                     AND co.category_id = c.id AND co.month = ?
                    WHERE c.owner_id = ? AND c.budget_id = ?
                      AND c.deleted_at IS NULL AND g.deleted_at IS NULL
                    ORDER BY g.position, g.name, c.position, c.name, c.id
                    """,
                    (month, month, owner_id, budget_id),
                ).fetchall()
            ]
            activity_rows = db.execute(
                """
                SELECT category_id, SUM(amount_minor) AS activity_minor
                FROM (
                    SELECT t.category_id, t.amount_minor
                    FROM finance_transactions t
                    WHERE t.owner_id = ? AND t.budget_id = ?
                      AND substr(t.occurred_on, 1, 7) = ?
                      AND t.deleted_at IS NULL AND t.parent_id IS NULL
                      AND t.category_id IS NOT NULL
                    UNION ALL
                    SELECT s.category_id, s.amount_minor
                    FROM finance_transaction_splits s
                    JOIN finance_transactions t ON t.id = s.transaction_id
                    WHERE s.owner_id = ? AND t.budget_id = ?
                      AND substr(t.occurred_on, 1, 7) = ?
                      AND t.deleted_at IS NULL
                )
                GROUP BY category_id
                """,
                (
                    owner_id,
                    budget_id,
                    month,
                    owner_id,
                    budget_id,
                    month,
                ),
            ).fetchall()
        activity = {
            row["category_id"]: int(row["activity_minor"] or 0)
            for row in activity_rows
        }
        for category in categories:
            category["activity_minor"] = activity.get(category["category_id"], 0)
            category["available_minor"] = compute_envelope_month(
                int(category["budgeted_minor"]),
                category["activity_minor"],
                int(category["carryover_minor"]),
            )
            category["budgeted"] = _money_text(category["budgeted_minor"])
            category["activity"] = _money_text(category["activity_minor"])
            category["available"] = _money_text(category["available_minor"])
        return {
            "budget_id": budget_id,
            "budget_type": budget["budget_type"],
            "currency": budget["currency"],
            "month": month,
            "categories": categories,
            "total_budgeted_minor": sum(
                int(item["budgeted_minor"]) for item in categories
            ),
            "total_activity_minor": sum(
                int(item["activity_minor"]) for item in categories
            ),
            "total_available_minor": sum(
                int(item["available_minor"]) for item in categories
            ),
        }
