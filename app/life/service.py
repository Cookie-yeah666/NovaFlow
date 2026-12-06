"""Local-first life workspace storage and aggregation."""

from __future__ import annotations

import calendar
import base64
import csv
import io
import json
import re
import sqlite3
import threading
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Iterator
from uuid import uuid4

import httpx

from app.auth.models import AuthUser
from app.finance.service import FinanceService
from app.finance.store import FinanceStore
from app.life.habit_engine import (
    ENTRY_NO,
    ENTRY_SKIP,
    ENTRY_UNKNOWN,
    HabitFrequency,
    compute_numerical_strength,
    compute_strength,
    compute_streak,
)


SCHEMA = """
CREATE TABLE IF NOT EXISTS life_schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS life_habits (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    name TEXT NOT NULL,
    habit_type TEXT NOT NULL DEFAULT 'boolean',
    question TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '#2D7560',
    frequency_numerator INTEGER NOT NULL DEFAULT 1,
    frequency_denominator INTEGER NOT NULL DEFAULT 1,
    target_value REAL NOT NULL DEFAULT 0,
    target_type TEXT NOT NULL DEFAULT 'at_least',
    unit TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    position INTEGER NOT NULL DEFAULT 0,
    archived INTEGER NOT NULL DEFAULT 0,
    reminder_hour INTEGER,
    reminder_minute INTEGER,
    reminder_days TEXT NOT NULL DEFAULT '0,1,2,3,4,5,6',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS ix_life_habits_owner
    ON life_habits(owner_id, created_at);

CREATE TABLE IF NOT EXISTS life_checkins (
    habit_id TEXT NOT NULL REFERENCES life_habits(id) ON DELETE CASCADE,
    owner_id TEXT NOT NULL,
    checkin_date TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    PRIMARY KEY(habit_id, checkin_date)
);

CREATE INDEX IF NOT EXISTS ix_life_checkins_owner_date
    ON life_checkins(owner_id, checkin_date);

CREATE TABLE IF NOT EXISTS life_habit_entries (
    habit_id TEXT NOT NULL REFERENCES life_habits(id) ON DELETE CASCADE,
    owner_id TEXT NOT NULL,
    entry_date TEXT NOT NULL,
    value INTEGER NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    photo_path TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(habit_id, entry_date)
);

CREATE INDEX IF NOT EXISTS ix_life_habit_entries_owner_date
    ON life_habit_entries(owner_id, entry_date);

CREATE TABLE IF NOT EXISTS life_habit_preferences (
    owner_id TEXT PRIMARY KEY,
    single_click INTEGER NOT NULL DEFAULT 1,
    skip_enabled INTEGER NOT NULL DEFAULT 1,
    unknown_enabled INTEGER NOT NULL DEFAULT 0,
    midnight_delay INTEGER NOT NULL DEFAULT 0,
    first_weekday INTEGER NOT NULL DEFAULT 0,
    animations INTEGER NOT NULL DEFAULT 1,
    hide_completed INTEGER NOT NULL DEFAULT 0,
    oldest_first INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS life_fitness (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    occurred_on TEXT NOT NULL,
    activity TEXT NOT NULL,
    minutes INTEGER NOT NULL,
    intensity TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_life_fitness_owner_date
    ON life_fitness(owner_id, occurred_on);

CREATE TABLE IF NOT EXISTS life_transactions (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    occurred_on TEXT NOT NULL,
    kind TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    category TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_life_transactions_owner_date
    ON life_transactions(owner_id, occurred_on);

CREATE TABLE IF NOT EXISTS life_budgets (
    owner_id TEXT PRIMARY KEY,
    monthly_limit_cents INTEGER NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS life_moods (
    owner_id TEXT NOT NULL,
    mood_date TEXT NOT NULL,
    mood INTEGER NOT NULL,
    energy INTEGER NOT NULL,
    sleep_hours REAL,
    note TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL,
    PRIMARY KEY(owner_id, mood_date)
);

CREATE INDEX IF NOT EXISTS ix_life_moods_owner_date
    ON life_moods(owner_id, mood_date);

CREATE TABLE IF NOT EXISTS life_shows (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    title TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    progress_current INTEGER NOT NULL DEFAULT 0,
    progress_total INTEGER,
    platform TEXT NOT NULL DEFAULT '',
    rating INTEGER,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_life_shows_owner_updated
    ON life_shows(owner_id, updated_at);

CREATE TABLE IF NOT EXISTS life_saved_topics (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    published_at TEXT NOT NULL DEFAULT '',
    saved_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_life_saved_topics_owner_url
    ON life_saved_topics(owner_id, url);
"""


FEEDS = (
    ("少数派", "https://sspai.com/feed"),
    ("36氪", "https://36kr.com/feed"),
    ("IT之家", "https://www.ithome.com/rss/"),
    ("BBC 中文", "https://feeds.bbci.co.uk/zhongwen/simp/rss.xml"),
)

_TAG_RE = re.compile(r"<[^>]+>")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _today() -> str:
    return date.today().isoformat()


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12]}"


def _owner(user: AuthUser) -> str:
    return user.user_id or user.username or "anonymous"


def _date(value: str | None, *, fallback: str | None = None) -> str:
    candidate = value or fallback or _today()
    try:
        return date.fromisoformat(candidate).isoformat()
    except ValueError as exc:
        raise LifeError("日期格式应为 YYYY-MM-DD", code="invalid_date", status_code=422) from exc


def _month(value: str | None) -> str:
    candidate = value or date.today().strftime("%Y-%m")
    try:
        datetime.strptime(candidate, "%Y-%m")
    except ValueError as exc:
        raise LifeError("月份格式应为 YYYY-MM", code="invalid_month", status_code=422) from exc
    return candidate


def _money(value: float) -> int:
    return int(round(float(value) * 100))


def _clean_text(value: str | None, limit: int) -> str:
    text = _TAG_RE.sub(" ", str(value or ""))
    return " ".join(text.split())[:limit]


def _parse_time(value: str | None) -> str:
    raw = str(value or "").strip()
    if not raw:
        return _now()
    try:
        parsed = parsedate_to_datetime(raw)
    except (TypeError, ValueError, OverflowError):
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return raw[:64]
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")


class LifeError(ValueError):
    def __init__(self, message: str, *, code: str = "life_error", status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class LifeService:
    """Life records isolated by account and stored in a domain SQLite file."""

    def __init__(
        self,
        db_path: Path,
        finance_service: FinanceService | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._news_lock = threading.Lock()
        self._news_cache: dict[str, Any] | None = None
        self._news_cached_at = 0.0
        self._initialize()
        self.finance_service = finance_service or FinanceService(
            FinanceStore(self.db_path),
            legacy_db_path=self.db_path,
        )

    @contextmanager
    def _connect(self) -> Iterator[Any]:
        connection = sqlite3.connect(self.db_path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=5000")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as db:
            db.executescript(SCHEMA)
            db.execute(
                "INSERT OR IGNORE INTO life_schema_meta(key, value) "
                "VALUES('schema_version', '2')"
            )
            db.execute(
                "UPDATE life_schema_meta SET value = '2' WHERE key = 'schema_version'"
            )
            self._migrate_habit_schema(db)

    def _migrate_habit_schema(self, db: Any) -> None:
        columns = {
            row["name"] for row in db.execute("PRAGMA table_info(life_habits)").fetchall()
        }
        additions = {
            "habit_type": "TEXT NOT NULL DEFAULT 'boolean'",
            "question": "TEXT NOT NULL DEFAULT ''",
            "description": "TEXT NOT NULL DEFAULT ''",
            "color": "TEXT NOT NULL DEFAULT '#2D7560'",
            "frequency_numerator": "INTEGER NOT NULL DEFAULT 1",
            "frequency_denominator": "INTEGER NOT NULL DEFAULT 1",
            "target_value": "REAL NOT NULL DEFAULT 0",
            "target_type": "TEXT NOT NULL DEFAULT 'at_least'",
            "unit": "TEXT NOT NULL DEFAULT ''",
            "category": "TEXT NOT NULL DEFAULT ''",
            "position": "INTEGER NOT NULL DEFAULT 0",
            "archived": "INTEGER NOT NULL DEFAULT 0",
            "reminder_hour": "INTEGER",
            "reminder_minute": "INTEGER",
            "reminder_days": "TEXT NOT NULL DEFAULT '0,1,2,3,4,5,6'",
            "updated_at": "TEXT NOT NULL DEFAULT ''",
        }
        for name, definition in additions.items():
            if name not in columns:
                db.execute(f"ALTER TABLE life_habits ADD COLUMN {name} {definition}")
        db.execute("UPDATE life_habits SET updated_at = created_at WHERE updated_at = ''")
        preference_columns = {
            row["name"]
            for row in db.execute(
                "PRAGMA table_info(life_habit_preferences)"
            ).fetchall()
        }
        for name, definition in {
            "hide_completed": "INTEGER NOT NULL DEFAULT 0",
            "oldest_first": "INTEGER NOT NULL DEFAULT 0",
        }.items():
            if name not in preference_columns:
                db.execute(
                    f"ALTER TABLE life_habit_preferences ADD COLUMN {name} {definition}"
                )
        db.execute(
            """
            INSERT OR IGNORE INTO life_habit_entries
                (habit_id, owner_id, entry_date, value, notes, photo_path, created_at, updated_at)
            SELECT habit_id, owner_id, checkin_date, 2, note, '', updated_at, updated_at
            FROM life_checkins
            """
        )

    @staticmethod
    def _frequency_label(numerator: int, denominator: int) -> str:
        if numerator == 1 and denominator == 1:
            return "每天"
        if numerator == 1:
            return f"每 {denominator} 天"
        if denominator == 7:
            return f"每周 {numerator} 次"
        if denominator in {30, 31}:
            return f"每月 {numerator} 次"
        return f"{denominator} 天 {numerator} 次"

    def _habit_dict(self, row: Any) -> dict[str, Any]:
        reminder = None
        if row["reminder_hour"] is not None and row["reminder_minute"] is not None:
            reminder = {
                "hour": row["reminder_hour"],
                "minute": row["reminder_minute"],
                "days": [
                    int(value)
                    for value in str(row["reminder_days"] or "").split(",")
                    if value.strip().isdigit()
                ],
            }
        return {
            "id": row["id"],
            "name": row["name"],
            "type": row["habit_type"],
            "question": row["question"],
            "description": row["description"],
            "color": row["color"],
            "frequency": {
                "numerator": row["frequency_numerator"],
                "denominator": row["frequency_denominator"],
                "label": self._frequency_label(
                    row["frequency_numerator"],
                    row["frequency_denominator"],
                ),
            },
            "target_value": row["target_value"],
            "target_type": row["target_type"],
            "unit": row["unit"],
            "category": row["category"],
            "position": row["position"],
            "archived": bool(row["archived"]),
            "reminder": reminder,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    # --------------------------------------------------------------- overview
    def overview(self, user: AuthUser) -> dict[str, Any]:
        owner = _owner(user)
        today = _today()
        month = today[:7]
        finance_overview = self.finance_service.overview(user, month)
        with self._connect() as db:
            habit_count = db.execute(
                "SELECT COUNT(*) FROM life_habits WHERE owner_id = ?", (owner,)
            ).fetchone()[0]
            checkin_count = db.execute(
                """
                SELECT COUNT(*) FROM life_habit_entries e
                JOIN life_habits h ON h.id = e.habit_id
                WHERE e.owner_id = ? AND e.entry_date = ?
                  AND h.owner_id = ? AND e.value NOT IN (0, -1)
                """,
                (owner, today, owner),
            ).fetchone()[0]
            fitness_row = db.execute(
                "SELECT COALESCE(SUM(minutes), 0), COUNT(*) FROM life_fitness "
                "WHERE owner_id = ? AND occurred_on = ?",
                (owner, today),
            ).fetchone()
            mood = db.execute(
                "SELECT mood, energy, sleep_hours, note FROM life_moods "
                "WHERE owner_id = ? AND mood_date = ?",
                (owner, today),
            ).fetchone()
            saved_topics = db.execute(
                "SELECT COUNT(*) FROM life_saved_topics WHERE owner_id = ?", (owner,)
            ).fetchone()[0]
            shows = db.execute(
                "SELECT COUNT(*) FROM life_shows WHERE owner_id = ? AND status = 'watching'",
                (owner,),
            ).fetchone()[0]
        income = finance_overview["income"]
        expense = finance_overview["expense"]
        return {
            "date": today,
            "month": month,
            "habits": habit_count,
            "today_checkins": checkin_count,
            "fitness_minutes": fitness_row[0],
            "fitness_sessions": fitness_row[1],
            "income": round(income, 2),
            "expense": round(expense, 2),
            "balance": round(income - expense, 2),
            "mood": dict(mood) if mood else None,
            "saved_topics": saved_topics,
            "watching_shows": shows,
        }

    # ---------------------------------------------------------------- checkin
    def _habit_rows(self, db: Any, owner: str, month: str) -> list[dict[str, Any]]:
        year, month_number = (int(value) for value in month.split("-"))
        days = calendar.monthrange(year, month_number)[1]
        habits = [dict(row) for row in db.execute(
            "SELECT id, name, created_at FROM life_habits "
            "WHERE owner_id = ? ORDER BY created_at, rowid",
            (owner,),
        ).fetchall()]
        entries = db.execute(
            """
            SELECT habit_id, checkin_date, note
            FROM life_checkins
            WHERE owner_id = ? AND substr(checkin_date, 1, 7) = ?
            """,
            (owner, month),
        ).fetchall()
        by_habit: dict[str, dict[str, dict[str, str]]] = {}
        for row in entries:
            by_habit.setdefault(row["habit_id"], {})[row["checkin_date"]] = {
                "note": row["note"]
            }
        all_dates = db.execute(
            "SELECT habit_id, checkin_date FROM life_checkins "
            "WHERE owner_id = ? ORDER BY checkin_date DESC",
            (owner,),
        ).fetchall()
        date_map: dict[str, list[str]] = {}
        for row in all_dates:
            date_map.setdefault(row["habit_id"], []).append(row["checkin_date"])
        for habit in habits:
            dates = date_map.get(habit["id"], [])
            habit["entries"] = by_habit.get(habit["id"], {})
            habit["month_count"] = len(habit["entries"])
            habit["streak"] = self._streak(dates)
        return {"days": days, "items": habits, "month": month}

    @staticmethod
    def _streak(dates: list[str]) -> int:
        parsed = sorted({date.fromisoformat(value) for value in dates}, reverse=True)
        if not parsed:
            return 0
        cursor = date.today()
        if parsed[0] != cursor:
            cursor -= timedelta(days=1)
        if parsed[0] != cursor:
            return 0
        count = 0
        for item in parsed:
            if item == cursor:
                count += 1
                cursor -= timedelta(days=1)
            elif item < cursor:
                break
        return count

    def checkins(self, user: AuthUser, month: str | None = None) -> dict[str, Any]:
        normalized = _month(month)
        with self._connect() as db:
            return self._habit_rows(db, _owner(user), normalized)

    def create_habit(self, user: AuthUser, name: str) -> dict[str, Any]:
        clean = " ".join(name.split())[:60]
        if not clean:
            raise LifeError("习惯名称不能为空", code="habit_name_required", status_code=422)
        item = {
            "id": _id("habit"),
            "owner_id": _owner(user),
            "name": clean,
            "created_at": _now(),
        }
        with self._connect() as db:
            db.execute(
                "INSERT INTO life_habits(id, owner_id, name, created_at) "
                "VALUES(:id, :owner_id, :name, :created_at)",
                item,
            )
        return item

    def get_habit(self, user: AuthUser, habit_id: str) -> dict[str, Any]:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM life_habits WHERE id = ? AND owner_id = ?",
                (habit_id, _owner(user)),
            ).fetchone()
        if row is None:
            raise LifeError("习惯不存在", code="habit_not_found", status_code=404)
        return self._habit_dict(row)

    @staticmethod
    def _normalize_reminder(value: Any) -> tuple[int | None, int | None, str]:
        if not value:
            return None, None, "0,1,2,3,4,5,6"
        hour = int(value.get("hour", 0))
        minute = int(value.get("minute", 0))
        days = sorted({int(day) for day in value.get("days", [])})
        if not 0 <= hour <= 23 or not 0 <= minute <= 59:
            raise LifeError("提醒时间无效", code="invalid_reminder", status_code=422)
        if any(day < 0 or day > 6 for day in days):
            raise LifeError("提醒星期无效", code="invalid_reminder_days", status_code=422)
        return hour, minute, ",".join(str(day) for day in days)

    def create_habit_record(
        self,
        user: AuthUser,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        name = " ".join(str(payload.get("name") or "").split())[:80]
        if not name:
            raise LifeError("习惯名称不能为空", code="habit_name_required", status_code=422)
        habit_type = str(payload.get("type") or "boolean")
        if habit_type not in {"boolean", "numerical"}:
            raise LifeError("习惯类型无效", code="invalid_habit_type", status_code=422)
        try:
            frequency = HabitFrequency(
                int(payload.get("frequency_numerator", 1)),
                int(payload.get("frequency_denominator", 1)),
            )
        except (TypeError, ValueError) as exc:
            raise LifeError("习惯频率无效", code="invalid_frequency", status_code=422) from exc
        target_type = str(payload.get("target_type") or "at_least")
        if target_type not in {"at_least", "at_most"}:
            raise LifeError("目标类型无效", code="invalid_target_type", status_code=422)
        target_value = float(payload.get("target_value") or 0)
        if target_value < 0:
            raise LifeError("目标值不能为负", code="invalid_target", status_code=422)
        reminder_hour, reminder_minute, reminder_days = self._normalize_reminder(
            payload.get("reminder")
        )
        now = _now()
        with self._connect() as db:
            position = db.execute(
                "SELECT COALESCE(MAX(position), -1) + 1 FROM life_habits WHERE owner_id = ?",
                (_owner(user),),
            ).fetchone()[0]
            item = {
                "id": _id("habit"),
                "owner_id": _owner(user),
                "name": name,
                "habit_type": habit_type,
                "question": _clean_text(payload.get("question"), 300),
                "description": _clean_text(payload.get("description"), 3000),
                "color": _clean_text(payload.get("color"), 20) or "#2D7560",
                "frequency_numerator": frequency.numerator,
                "frequency_denominator": frequency.denominator,
                "target_value": target_value,
                "target_type": target_type,
                "unit": _clean_text(payload.get("unit"), 30),
                "category": _clean_text(payload.get("category"), 60),
                "position": position,
                "archived": 0,
                "reminder_hour": reminder_hour,
                "reminder_minute": reminder_minute,
                "reminder_days": reminder_days,
                "created_at": now,
                "updated_at": now,
            }
            db.execute(
                """
                INSERT INTO life_habits
                    (id, owner_id, name, habit_type, question, description, color,
                     frequency_numerator, frequency_denominator, target_value, target_type,
                     unit, category, position, archived, reminder_hour, reminder_minute,
                     reminder_days, created_at, updated_at)
                VALUES
                    (:id, :owner_id, :name, :habit_type, :question, :description, :color,
                     :frequency_numerator, :frequency_denominator, :target_value, :target_type,
                     :unit, :category, :position, :archived, :reminder_hour, :reminder_minute,
                     :reminder_days, :created_at, :updated_at)
                """,
                item,
            )
        return self.get_habit(user, item["id"])

    def update_habit_record(
        self,
        user: AuthUser,
        habit_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        current = self.get_habit(user, habit_id)
        if "name" in payload:
            name = " ".join(str(payload.get("name") or "").split())[:80]
            if not name:
                raise LifeError("习惯名称不能为空", code="habit_name_required", status_code=422)
            current["name"] = name
        if "type" in payload:
            if payload["type"] not in {"boolean", "numerical"}:
                raise LifeError("习惯类型无效", code="invalid_habit_type", status_code=422)
            current["type"] = payload["type"]
        if "frequency_numerator" in payload or "frequency_denominator" in payload:
            try:
                frequency = HabitFrequency(
                    int(payload.get("frequency_numerator", current["frequency"]["numerator"])),
                    int(payload.get("frequency_denominator", current["frequency"]["denominator"])),
                )
            except (TypeError, ValueError) as exc:
                raise LifeError("习惯频率无效", code="invalid_frequency", status_code=422) from exc
            current["frequency"] = {
                "numerator": frequency.numerator,
                "denominator": frequency.denominator,
                "label": self._frequency_label(frequency.numerator, frequency.denominator),
            }
        for field in ("question", "description", "color", "target_type", "unit", "category"):
            if field in payload:
                current[field] = payload[field]
        if "target_value" in payload:
            current["target_value"] = float(payload["target_value"] or 0)
        if "reminder" in payload:
            hour, minute, days = self._normalize_reminder(payload["reminder"])
            current["reminder"] = (
                {"hour": hour, "minute": minute, "days": [int(v) for v in days.split(",") if v]}
                if hour is not None
                else None
            )
        if current["target_type"] not in {"at_least", "at_most"}:
            raise LifeError("目标类型无效", code="invalid_target_type", status_code=422)
        if current["target_value"] < 0:
            raise LifeError("目标值不能为负", code="invalid_target", status_code=422)
        reminder = current.get("reminder")
        reminder_days = (
            ",".join(str(day) for day in reminder["days"]) if reminder else "0,1,2,3,4,5,6"
        )
        with self._connect() as db:
            db.execute(
                """
                UPDATE life_habits SET
                    name=?, habit_type=?, question=?, description=?, color=?,
                    frequency_numerator=?, frequency_denominator=?, target_value=?, target_type=?,
                    unit=?, category=?, reminder_hour=?, reminder_minute=?, reminder_days=?,
                    updated_at=?
                WHERE id=? AND owner_id=?
                """,
                (
                    current["name"],
                    current["type"],
                    _clean_text(current["question"], 300),
                    _clean_text(current["description"], 3000),
                    _clean_text(current["color"], 20) or "#2D7560",
                    current["frequency"]["numerator"],
                    current["frequency"]["denominator"],
                    current["target_value"],
                    current["target_type"],
                    _clean_text(current["unit"], 30),
                    _clean_text(current["category"], 60),
                    reminder["hour"] if reminder else None,
                    reminder["minute"] if reminder else None,
                    reminder_days,
                    _now(),
                    habit_id,
                    _owner(user),
                ),
            )
        return self.get_habit(user, habit_id)

    def archive_habits(self, user: AuthUser, habit_ids: list[str], archived: bool) -> bool:
        if not habit_ids:
            return True
        placeholders = ",".join("?" for _ in habit_ids)
        with self._connect() as db:
            cursor = db.execute(
                f"UPDATE life_habits SET archived=?, updated_at=? "
                f"WHERE owner_id=? AND id IN ({placeholders})",
                (1 if archived else 0, _now(), _owner(user), *habit_ids),
            )
        return cursor.rowcount == len(habit_ids)

    def rename_category(self, user: AuthUser, old_name: str, new_name: str) -> int:
        clean_old = _clean_text(old_name, 60)
        clean_new = _clean_text(new_name, 60)
        if not clean_old or not clean_new:
            raise LifeError("分类名称不能为空", code="category_name_required", status_code=422)
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE life_habits SET category=?, updated_at=? "
                "WHERE owner_id=? AND category=?",
                (clean_new, _now(), _owner(user), clean_old),
            )
        return cursor.rowcount

    def habit_entries(
        self,
        user: AuthUser,
        habit_id: str,
        start: str,
        end: str,
    ) -> dict[str, Any]:
        self.get_habit(user, habit_id)
        with self._connect() as db:
            rows = [
                dict(row)
                for row in db.execute(
                    """
                    SELECT habit_id, entry_date, value, notes, photo_path, created_at, updated_at
                    FROM life_habit_entries
                    WHERE habit_id = ? AND owner_id = ? AND entry_date >= ? AND entry_date <= ?
                    ORDER BY entry_date
                    """,
                    (habit_id, _owner(user), _date(start), _date(end)),
                ).fetchall()
            ]
        return {"items": rows, "total": len(rows)}

    def set_habit_entry(
        self,
        user: AuthUser,
        habit_id: str,
        entry_date: str,
        *,
        state: str,
        numeric_value: float | None = None,
        notes: str = "",
    ) -> dict[str, Any]:
        habit = self.get_habit(user, habit_id)
        state_values = {"unknown": -1, "no": 0, "auto": 1, "yes": 2, "skip": 3}
        if state not in state_values:
            raise LifeError("记录状态无效", code="invalid_entry_state", status_code=422)
        value = state_values[state]
        if habit["type"] == "numerical" and numeric_value is not None:
            if numeric_value < 0:
                raise LifeError("记录值不能为负", code="invalid_numeric_value", status_code=422)
            value = int(round(float(numeric_value) * 1000))
        normalized_date = _date(entry_date)
        now = _now()
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO life_habit_entries
                    (habit_id, owner_id, entry_date, value, notes, photo_path, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, '', ?, ?)
                ON CONFLICT(habit_id, entry_date) DO UPDATE SET
                    value = excluded.value,
                    notes = excluded.notes,
                    updated_at = excluded.updated_at
                """,
                (
                    habit_id,
                    _owner(user),
                    normalized_date,
                    value,
                    _clean_text(notes, 3000),
                    now,
                    now,
                ),
            )
            row = db.execute(
                "SELECT * FROM life_habit_entries WHERE habit_id=? AND entry_date=?",
                (habit_id, normalized_date),
            ).fetchone()
        result = dict(row)
        result["numeric_value"] = (
            round(result["value"] / 1000, 3) if result["value"] >= 0 else None
        )
        return result

    def reorder_habits(self, user: AuthUser, habit_ids: list[str]) -> list[str]:
        owner = _owner(user)
        with self._connect() as db:
            owned = {
                row["id"]
                for row in db.execute(
                    "SELECT id FROM life_habits WHERE owner_id=?", (owner,)
                ).fetchall()
            }
            if any(item not in owned for item in habit_ids):
                raise LifeError("部分习惯不存在", code="habit_not_found", status_code=404)
            for position, habit_id in enumerate(habit_ids):
                db.execute(
                    "UPDATE life_habits SET position=?, updated_at=? "
                    "WHERE id=? AND owner_id=?",
                    (position, _now(), habit_id, owner),
                )
        return habit_ids

    def delete_habits_bulk(self, user: AuthUser, habit_ids: list[str]) -> int:
        if not habit_ids:
            return 0
        placeholders = ",".join("?" for _ in habit_ids)
        with self._connect() as db:
            cursor = db.execute(
                f"DELETE FROM life_habits WHERE owner_id=? AND id IN ({placeholders})",
                (_owner(user), *habit_ids),
            )
        return cursor.rowcount

    @staticmethod
    def _preferences_dict(row: Any | None) -> dict[str, Any]:
        if row is None:
            return {
                "single_click": True,
                "skip_enabled": True,
                "unknown_enabled": False,
                "midnight_delay": False,
                "first_weekday": 0,
                "animations": True,
                "hide_completed": False,
                "oldest_first": False,
            }
        return {
            "single_click": bool(row["single_click"]),
            "skip_enabled": bool(row["skip_enabled"]),
            "unknown_enabled": bool(row["unknown_enabled"]),
            "midnight_delay": bool(row["midnight_delay"]),
            "first_weekday": row["first_weekday"],
            "animations": bool(row["animations"]),
            "hide_completed": bool(row["hide_completed"]),
            "oldest_first": bool(row["oldest_first"]),
        }

    def habit_preferences(self, user: AuthUser) -> dict[str, Any]:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM life_habit_preferences WHERE owner_id=?",
                (_owner(user),),
            ).fetchone()
        return self._preferences_dict(row)

    def update_habit_preferences(
        self,
        user: AuthUser,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        current = self.habit_preferences(user)
        for field in (
            "single_click",
            "skip_enabled",
            "unknown_enabled",
            "midnight_delay",
            "first_weekday",
            "animations",
            "hide_completed",
            "oldest_first",
        ):
            if field in payload and payload[field] is not None:
                current[field] = payload[field]
        if current["first_weekday"] not in range(7):
            raise LifeError("一周起始日无效", code="invalid_first_weekday", status_code=422)
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO life_habit_preferences
                    (owner_id, single_click, skip_enabled, unknown_enabled,
                     midnight_delay, first_weekday, animations, hide_completed,
                     oldest_first, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(owner_id) DO UPDATE SET
                    single_click=excluded.single_click,
                    skip_enabled=excluded.skip_enabled,
                    unknown_enabled=excluded.unknown_enabled,
                    midnight_delay=excluded.midnight_delay,
                    first_weekday=excluded.first_weekday,
                    animations=excluded.animations,
                    hide_completed=excluded.hide_completed,
                    oldest_first=excluded.oldest_first,
                    updated_at=excluded.updated_at
                """,
                (
                    _owner(user),
                    int(current["single_click"]),
                    int(current["skip_enabled"]),
                    int(current["unknown_enabled"]),
                    int(current["midnight_delay"]),
                    current["first_weekday"],
                    int(current["animations"]),
                    int(current["hide_completed"]),
                    int(current["oldest_first"]),
                    _now(),
                ),
            )
        return current

    def export_habit_json(self, user: AuthUser) -> dict[str, Any]:
        owner = _owner(user)
        with self._connect() as db:
            habits = [
                self._habit_dict(row)
                for row in db.execute(
                    "SELECT * FROM life_habits WHERE owner_id=? ORDER BY position, created_at",
                    (owner,),
                ).fetchall()
            ]
            entries = [
                dict(row)
                for row in db.execute(
                    "SELECT * FROM life_habit_entries WHERE owner_id=? ORDER BY habit_id, entry_date",
                    (owner,),
                ).fetchall()
            ]
        return {
            "format": "studyforge-life-habits",
            "version": 1,
            "exported_at": _now(),
            "habits": habits,
            "entries": entries,
            "preferences": self.habit_preferences(user),
        }

    def export_habit_csv(self, user: AuthUser) -> bytes:
        payload = self.export_habit_json(user)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            habit_buffer = io.StringIO()
            habit_writer = csv.writer(habit_buffer)
            habit_writer.writerow(
                [
                    "id",
                    "name",
                    "type",
                    "question",
                    "description",
                    "category",
                    "color",
                    "frequency_numerator",
                    "frequency_denominator",
                    "target_value",
                    "target_type",
                    "unit",
                    "archived",
                ]
            )
            for habit in payload["habits"]:
                habit_writer.writerow(
                    [
                        habit["id"],
                        habit["name"],
                        habit["type"],
                        habit["question"],
                        habit["description"],
                        habit["category"],
                        habit["color"],
                        habit["frequency"]["numerator"],
                        habit["frequency"]["denominator"],
                        habit["target_value"],
                        habit["target_type"],
                        habit["unit"],
                        int(habit["archived"]),
                    ]
                )
            entry_buffer = io.StringIO()
            entry_writer = csv.writer(entry_buffer)
            entry_writer.writerow(
                ["habit_id", "date", "value", "state", "notes"]
            )
            for entry in payload["entries"]:
                entry_writer.writerow(
                    [
                        entry["habit_id"],
                        entry["entry_date"],
                        entry["value"],
                        self._entry_state(entry["value"]),
                        entry["notes"],
                    ]
                )
            archive.writestr("Habits.csv", "\ufeff" + habit_buffer.getvalue())
            archive.writestr("Entries.csv", "\ufeff" + entry_buffer.getvalue())
        return buffer.getvalue()

    def import_loop_database(self, user: AuthUser, content: bytes) -> dict[str, Any]:
        if len(content) > 50 * 1024 * 1024:
            raise LifeError("Loop 备份文件过大", code="import_too_large", status_code=413)
        colors = [
            "#D32F2F",
            "#C2185B",
            "#7B1FA2",
            "#512DA8",
            "#303F9F",
            "#1976D2",
            "#0288D1",
            "#00796B",
            "#388E3C",
            "#689F38",
            "#F57C00",
            "#E64A19",
            "#5D4037",
            "#455A64",
            "#B71C1C",
            "#AD1457",
            "#6A1B9A",
            "#283593",
            "#1565C0",
            "#00695C",
        ]
        imported_habits = 0
        imported_entries = 0
        owner = _owner(user)
        with tempfile.TemporaryDirectory(prefix="studyforge-loop-import-") as temp_dir:
            source_path = Path(temp_dir) / "loop.db"
            source_path.write_bytes(content)
            try:
                source = sqlite3.connect(source_path)
                source.row_factory = sqlite3.Row
                tables = {
                    row["name"]
                    for row in source.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                if not {"Habits", "Repetitions"} <= tables:
                    raise LifeError("不是有效的 Loop 备份", code="invalid_loop_backup")
                habit_columns = {
                    row["name"] for row in source.execute("PRAGMA table_info(Habits)")
                }
                repetition_columns = {
                    row["name"] for row in source.execute("PRAGMA table_info(Repetitions)")
                }
                select_columns = [
                    field if field in habit_columns else f"NULL AS {field}"
                    for field in (
                        "id",
                        "name",
                        "description",
                        "question",
                        "freq_num",
                        "freq_den",
                        "color",
                        "position",
                        "reminder_hour",
                        "reminder_min",
                        "reminder_days",
                        "archived",
                        "type",
                        "target_value",
                        "target_type",
                        "unit",
                        "uuid",
                        "category",
                    )
                ]
                source_habits = source.execute(
                    f"SELECT {', '.join(select_columns)} FROM Habits ORDER BY position, id"
                ).fetchall()
                source.close()
                now = _now()
                with self._connect() as db:
                    max_position = db.execute(
                        "SELECT COALESCE(MAX(position), -1) FROM life_habits WHERE owner_id=?",
                        (owner,),
                    ).fetchone()[0]
                    id_map: dict[int, str] = {}
                    for offset, item in enumerate(source_habits, start=1):
                        old_id = int(item["id"])
                        new_id = _id("habit")
                        id_map[old_id] = new_id
                        reminder_days_value = int(item["reminder_days"] or 127)
                        reminder_days = [
                            day for day in range(7) if reminder_days_value & (1 << day)
                        ]
                        color_index = int(item["color"] or 0)
                        db.execute(
                            """
                            INSERT INTO life_habits
                                (id, owner_id, name, habit_type, question, description, color,
                                 frequency_numerator, frequency_denominator, target_value,
                                 target_type, unit, category, position, archived,
                                 reminder_hour, reminder_minute, reminder_days, created_at, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                new_id,
                                owner,
                                str(item["name"] or "Loop 习惯"),
                                "numerical" if int(item["type"] or 0) == 1 else "boolean",
                                str(item["question"] or ""),
                                str(item["description"] or ""),
                                colors[color_index % len(colors)],
                                int(item["freq_num"] or 1),
                                int(item["freq_den"] or 1),
                                float(item["target_value"] or 0),
                                "at_most" if int(item["target_type"] or 0) == 1 else "at_least",
                                str(item["unit"] or ""),
                                str(item["category"] or ""),
                                max_position + offset,
                                int(item["archived"] or 0),
                                item["reminder_hour"],
                                item["reminder_min"],
                                ",".join(str(day) for day in reminder_days),
                                now,
                                now,
                            ),
                        )
                        imported_habits += 1
                    source = sqlite3.connect(source_path)
                    source.row_factory = sqlite3.Row
                    notes_select = "notes" if "notes" in repetition_columns else "NULL AS notes"
                    repetitions = source.execute(
                        f"SELECT habit, timestamp, value, {notes_select} FROM Repetitions"
                    ).fetchall()
                    source.close()
                    for repetition in repetitions:
                        new_id = id_map.get(int(repetition["habit"]))
                        if not new_id:
                            continue
                        timestamp = int(repetition["timestamp"])
                        entry_date = datetime.fromtimestamp(
                            timestamp / 1000, timezone.utc
                        ).date().isoformat()
                        db.execute(
                            """
                            INSERT INTO life_habit_entries
                                (habit_id, owner_id, entry_date, value, notes, photo_path,
                                 created_at, updated_at)
                            VALUES (?, ?, ?, ?, ?, '', ?, ?)
                            ON CONFLICT(habit_id, entry_date) DO UPDATE SET
                                value=excluded.value, notes=excluded.notes,
                                updated_at=excluded.updated_at
                            """,
                            (
                                new_id,
                                owner,
                                entry_date,
                                int(repetition["value"] or 0),
                                str(repetition["notes"] or ""),
                                now,
                                now,
                            ),
                        )
                        imported_entries += 1
            except LifeError:
                raise
            except (sqlite3.DatabaseError, OSError, ValueError) as exc:
                raise LifeError("Loop 备份无法解析", code="invalid_loop_backup") from exc
        return {"habits": imported_habits, "entries": imported_entries}

    def import_habit_backup(
        self,
        user: AuthUser,
        filename: str,
        content: bytes,
    ) -> dict[str, Any]:
        """Import the same backup families accepted by Loop Habit Tracker."""
        if len(content) > 50 * 1024 * 1024:
            raise LifeError("习惯备份文件过大", code="import_too_large", status_code=413)
        suffix = Path(filename).suffix.casefold()
        if suffix == ".csv" or content.lstrip().startswith(
            b"HabitName,HabitDescription,HabitCategory"
        ):
            return self._import_habitbull_csv(user, content)
        if not content.startswith(b"SQLite format 3\x00"):
            raise LifeError(
                "无法识别备份格式，支持 Loop、Tickmate、Rewire 数据库和 HabitBull CSV",
                code="invalid_habit_backup",
            )

        with tempfile.TemporaryDirectory(prefix="studyforge-habit-import-") as temp_dir:
            source_path = Path(temp_dir) / "source.db"
            source_path.write_bytes(content)
            try:
                source = sqlite3.connect(source_path)
                tables = {
                    str(row[0]).casefold()
                    for row in source.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                source.close()
            except sqlite3.DatabaseError as exc:
                raise LifeError("习惯数据库无法解析", code="invalid_habit_backup") from exc

            if {"habits", "repetitions"} <= tables:
                return {
                    **self.import_loop_database(user, content),
                    "source": "loop",
                }
            if {"tracks", "track2groups"} <= tables:
                return {
                    **self._import_tickmate_database(user, source_path),
                    "source": "tickmate",
                }
            if {"checkins", "unit"} <= tables:
                return {
                    **self._import_rewire_database(user, source_path),
                    "source": "rewire",
                }
        raise LifeError(
            "数据库不是受支持的 Loop、Tickmate 或 Rewire 备份",
            code="invalid_habit_backup",
        )

    def _import_tickmate_database(
        self,
        user: AuthUser,
        source_path: Path,
    ) -> dict[str, Any]:
        owner = _owner(user)
        now = _now()
        imported_habits = 0
        imported_entries = 0
        source = sqlite3.connect(source_path)
        source.row_factory = sqlite3.Row
        try:
            tracks = source.execute(
                "SELECT _id, name, description FROM tracks ORDER BY _id"
            ).fetchall()
            with self._connect() as db:
                position = db.execute(
                    "SELECT COALESCE(MAX(position), -1) + 1 FROM life_habits "
                    "WHERE owner_id=?",
                    (owner,),
                ).fetchone()[0]
                for offset, track in enumerate(tracks):
                    category = source.execute(
                        """
                        SELECT g.name
                        FROM groups AS g
                        JOIN track2groups AS t2g ON t2g._group_id = g._id
                        WHERE t2g._track_id = ?
                        ORDER BY g."order" ASC, g._id ASC
                        LIMIT 1
                        """,
                        (track["_id"],),
                    ).fetchone()
                    habit_id = _id("habit")
                    db.execute(
                        """
                        INSERT INTO life_habits
                            (id, owner_id, name, habit_type, question, description, color,
                             frequency_numerator, frequency_denominator, target_value,
                             target_type, unit, category, position, archived,
                             reminder_hour, reminder_minute, reminder_days, created_at, updated_at)
                        VALUES (?, ?, ?, 'boolean', '', ?, '#2D7560', 1, 1, 0,
                                'at_least', '', ?, ?, 0, NULL, NULL,
                                '0,1,2,3,4,5,6', ?, ?)
                        """,
                        (
                            habit_id,
                            owner,
                            str(track["name"] or "Tickmate 习惯"),
                            str(track["description"] or ""),
                            str(category[0] if category else ""),
                            position + offset,
                            now,
                            now,
                        ),
                    )
                    imported_habits += 1
                    dates = source.execute(
                        "SELECT DISTINCT year, month, day FROM ticks "
                        "WHERE _track_id=? ORDER BY year, month, day",
                        (track["_id"],),
                    ).fetchall()
                    for tick in dates:
                        try:
                            entry_date = date(
                                int(tick["year"]),
                                int(tick["month"]) + 1,
                                int(tick["day"]),
                            ).isoformat()
                        except ValueError:
                            continue
                        db.execute(
                            """
                            INSERT OR IGNORE INTO life_habit_entries
                                (habit_id, owner_id, entry_date, value, notes, photo_path,
                                 created_at, updated_at)
                            VALUES (?, ?, ?, 2, '', '', ?, ?)
                            """,
                            (habit_id, owner, entry_date, now, now),
                        )
                        imported_entries += 1
        except sqlite3.DatabaseError as exc:
            raise LifeError(
                "Tickmate 备份无法解析", code="invalid_habit_backup"
            ) from exc
        finally:
            source.close()
        return {"habits": imported_habits, "entries": imported_entries}

    def _import_rewire_database(
        self,
        user: AuthUser,
        source_path: Path,
    ) -> dict[str, Any]:
        owner = _owner(user)
        now = _now()
        imported_habits = 0
        imported_entries = 0
        source = sqlite3.connect(source_path)
        source.row_factory = sqlite3.Row
        periods = (7, 31, 365)
        try:
            habits = source.execute(
                """
                SELECT _id, name, description, schedule, active_days,
                       repeating_count, days, period
                FROM habits ORDER BY _id
                """
            ).fetchall()
            with self._connect() as db:
                position = db.execute(
                    "SELECT COALESCE(MAX(position), -1) + 1 FROM life_habits "
                    "WHERE owner_id=?",
                    (owner,),
                ).fetchone()[0]
                for offset, item in enumerate(habits):
                    schedule = int(item["schedule"] or 0)
                    if schedule == 0:
                        active_days = [
                            value
                            for value in str(item["active_days"] or "").split(",")
                            if value.strip()
                        ]
                        numerator = max(1, len(active_days))
                        denominator = 7
                    elif schedule == 1:
                        numerator = max(1, int(item["days"] or 1))
                        period_index = max(0, min(2, int(item["period"] or 0)))
                        denominator = periods[period_index]
                    else:
                        numerator = 1
                        denominator = max(1, int(item["repeating_count"] or 1))

                    reminder = None
                    try:
                        reminder = source.execute(
                            "SELECT time, active_days FROM reminders "
                            "WHERE habit_id=? LIMIT 1",
                            (item["_id"],),
                        ).fetchone()
                    except sqlite3.DatabaseError:
                        reminder = None
                    reminder_hour = reminder_minute = None
                    reminder_days = "0,1,2,3,4,5,6"
                    if reminder is not None:
                        minutes = int(reminder["time"] or 0)
                        if 0 < minutes < 1440:
                            reminder_hour = minutes // 60
                            reminder_minute = minutes % 60
                            reminder_days = ",".join(
                                str((int(value) + 1) % 7)
                                for value in str(reminder["active_days"] or "").split(",")
                                if value.strip().isdigit()
                            )

                    habit_id = _id("habit")
                    db.execute(
                        """
                        INSERT INTO life_habits
                            (id, owner_id, name, habit_type, question, description, color,
                             frequency_numerator, frequency_denominator, target_value,
                             target_type, unit, category, position, archived,
                             reminder_hour, reminder_minute, reminder_days, created_at, updated_at)
                        VALUES (?, ?, ?, 'boolean', '', ?, '#2D7560', ?, ?, 0,
                                'at_least', '', '', ?, 0, ?, ?, ?, ?, ?)
                        """,
                        (
                            habit_id,
                            owner,
                            str(item["name"] or "Rewire 习惯"),
                            str(item["description"] or ""),
                            numerator,
                            denominator,
                            position + offset,
                            reminder_hour,
                            reminder_minute,
                            reminder_days,
                            now,
                            now,
                        ),
                    )
                    imported_habits += 1
                    checkins = source.execute(
                        "SELECT DISTINCT date FROM checkins "
                        "WHERE habit_id=? AND type=2 ORDER BY date",
                        (item["_id"],),
                    ).fetchall()
                    for checkin in checkins:
                        raw_date = str(checkin["date"] or "")
                        try:
                            entry_date = datetime.strptime(raw_date, "%Y%m%d").date().isoformat()
                        except ValueError:
                            continue
                        db.execute(
                            """
                            INSERT OR IGNORE INTO life_habit_entries
                                (habit_id, owner_id, entry_date, value, notes, photo_path,
                                 created_at, updated_at)
                            VALUES (?, ?, ?, 2, '', '', ?, ?)
                            """,
                            (habit_id, owner, entry_date, now, now),
                        )
                        imported_entries += 1
        except sqlite3.DatabaseError as exc:
            raise LifeError(
                "Rewire 备份无法解析", code="invalid_habit_backup"
            ) from exc
        finally:
            source.close()
        return {"habits": imported_habits, "entries": imported_entries}

    def _import_habitbull_csv(
        self,
        user: AuthUser,
        content: bytes,
    ) -> dict[str, Any]:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("latin-1")
        rows = list(csv.reader(io.StringIO(text)))
        if not rows or not rows[0] or rows[0][0].strip() != "HabitName":
            raise LifeError("不是有效的 HabitBull CSV", code="invalid_habit_backup")

        grouped: dict[str, dict[str, Any]] = {}
        for columns in rows[1:]:
            if len(columns) < 6:
                continue
            name = " ".join(columns[0].split())[:80]
            if not name:
                continue
            try:
                raw_value = float(columns[4].strip())
            except ValueError:
                raw_value = 0
            value = int(raw_value) if raw_value.is_integer() else raw_value
            raw_date = columns[3].strip()
            try:
                if "/" in raw_date:
                    month, day, year = raw_date.split("/")
                    entry_date = date(int(year), int(month), int(day)).isoformat()
                else:
                    entry_date = date.fromisoformat(raw_date).isoformat()
            except (TypeError, ValueError):
                continue
            group = grouped.setdefault(
                name,
                {
                    "description": " ".join(columns[1].split()),
                    "category": " ".join(columns[2].split()),
                    "numerical": False,
                    "entries": [],
                },
            )
            if value > 1 or not float(value).is_integer():
                group["numerical"] = True
            group["entries"].append(
                {
                    "date": entry_date,
                    "value": value,
                    "notes": columns[5].strip(),
                }
            )

        imported_entries = 0
        for name, group in grouped.items():
            habit = self.create_habit_record(
                user,
                {
                    "name": name,
                    "type": "numerical" if group["numerical"] else "boolean",
                    "description": group["description"],
                    "category": group["category"],
                    "frequency_numerator": 1,
                    "frequency_denominator": 1,
                },
            )
            for entry in group["entries"]:
                raw_value = float(entry["value"])
                if group["numerical"]:
                    stored_value = max(0, int(round(raw_value * 1000)))
                else:
                    stored_value = 2 if raw_value == 1 else 0
                self.set_habit_entry(
                    user,
                    habit["id"],
                    entry["date"],
                    state="no" if stored_value == 0 else "yes",
                    numeric_value=(
                        stored_value / 1000 if group["numerical"] else None
                    ),
                    notes=entry["notes"],
                )
                imported_entries += 1
        return {
            "habits": len(grouped),
            "entries": imported_entries,
            "source": "habitbull",
        }

    def import_habit_json(
        self,
        user: AuthUser,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        if payload.get("format") != "studyforge-life-habits":
            raise LifeError("不是 StudyForge 习惯备份", code="invalid_habit_backup")
        habits = payload.get("habits")
        entries = payload.get("entries") or []
        if not isinstance(habits, list) or not isinstance(entries, list):
            raise LifeError("习惯备份结构无效", code="invalid_habit_backup")
        id_map: dict[str, str] = {}
        imported_habits = 0
        for habit in habits:
            if not isinstance(habit, dict):
                raise LifeError("习惯备份结构无效", code="invalid_habit_backup")
            frequency = habit.get("frequency") or {}
            created = self.create_habit_record(
                user,
                {
                    **habit,
                    "frequency_numerator": frequency.get("numerator", 1),
                    "frequency_denominator": frequency.get("denominator", 1),
                },
            )
            id_map[str(habit.get("id") or "")] = created["id"]
            imported_habits += 1
        imported_entries = 0
        with self._connect() as db:
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                habit_id = id_map.get(str(entry.get("habit_id") or ""))
                if not habit_id:
                    continue
                value = int(entry.get("value") or 0)
                now = _now()
                db.execute(
                    """
                    INSERT INTO life_habit_entries
                        (habit_id, owner_id, entry_date, value, notes, photo_path,
                         created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(habit_id, entry_date) DO UPDATE SET
                        value=excluded.value, notes=excluded.notes,
                        photo_path=excluded.photo_path, updated_at=excluded.updated_at
                    """,
                    (
                        habit_id,
                        _owner(user),
                        _date(entry.get("entry_date")),
                        value,
                        _clean_text(entry.get("notes"), 3000),
                        str(entry.get("photo_path") or "")[:500],
                        entry.get("created_at") or now,
                        entry.get("updated_at") or now,
                    ),
                )
                imported_entries += 1
        preferences = payload.get("preferences")
        if isinstance(preferences, dict):
            self.update_habit_preferences(user, preferences)
        return {"habits": imported_habits, "entries": imported_entries}

    @staticmethod
    def _entry_state(value: int) -> str:
        return {
            -1: "unknown",
            0: "no",
            1: "auto",
            2: "yes",
            3: "skip",
        }.get(value, "numeric")

    def _entry_dict(self, row: Any, habit_type: str) -> dict[str, Any]:
        item = dict(row)
        value = int(item["value"])
        item["state"] = self._entry_state(value)
        item["numeric_value"] = (
            round(value / 1000, 3)
            if habit_type == "numerical" and value >= 0 and value > 3
            else None
        )
        return item

    @staticmethod
    def _best_streaks(dates: list[str]) -> list[dict[str, Any]]:
        parsed = sorted({date.fromisoformat(value) for value in dates})
        if not parsed:
            return []
        streaks: list[dict[str, Any]] = []
        start = parsed[0]
        end = parsed[0]
        for current in parsed[1:]:
            if current == end + timedelta(days=1):
                end = current
                continue
            streaks.append(
                {"start": start.isoformat(), "end": end.isoformat(), "length": (end - start).days + 1}
            )
            start = current
            end = current
        streaks.append(
            {"start": start.isoformat(), "end": end.isoformat(), "length": (end - start).days + 1}
        )
        return sorted(streaks, key=lambda item: item["length"], reverse=True)

    def _habit_entry_rows(
        self,
        db: Any,
        owner: str,
        habit_id: str,
        start: str,
        end: str,
    ) -> list[Any]:
        return db.execute(
            """
            SELECT * FROM life_habit_entries
            WHERE owner_id=? AND habit_id=? AND entry_date>=? AND entry_date<=?
            ORDER BY entry_date
            """,
            (owner, habit_id, start, end),
        ).fetchall()

    def list_habits(
        self,
        user: AuthUser,
        *,
        days: int = 14,
        query: str = "",
        category: str = "",
        status: str = "all",
        sort: str = "manual",
        show_archived: bool = False,
        hide_completed: bool = False,
        hide_entered: bool = False,
        end: str | None = None,
    ) -> dict[str, Any]:
        owner = _owner(user)
        end_date = date.fromisoformat(_date(end))
        start_date = end_date - timedelta(days=max(1, min(days, 365)) - 1)
        with self._connect() as db:
            habit_rows = db.execute(
                "SELECT * FROM life_habits WHERE owner_id=? ORDER BY position, created_at",
                (owner,),
            ).fetchall()
            all_entries = db.execute(
                "SELECT * FROM life_habit_entries WHERE owner_id=? AND entry_date<=? "
                "ORDER BY entry_date",
                (owner, end_date.isoformat()),
            ).fetchall()
        entries_by_habit: dict[str, list[Any]] = {}
        for row in all_entries:
            entries_by_habit.setdefault(row["habit_id"], []).append(row)

        items: list[dict[str, Any]] = []
        matched_total = 0
        matched_completed = 0
        needle = query.strip().casefold()
        for row in habit_rows:
            habit = self._habit_dict(row)
            rows = entries_by_habit.get(habit["id"], [])
            if habit["archived"] and not show_archived and status != "archived":
                continue
            searchable = " ".join(
                [
                    habit["name"],
                    habit["question"],
                    habit["description"],
                    habit["category"],
                    " ".join(item["notes"] for item in rows),
                ]
            ).casefold()
            if needle and needle not in searchable:
                continue
            if category and habit["category"] != category:
                continue
            visible_rows = [
                item
                for item in rows
                if start_date.isoformat() <= item["entry_date"] <= end_date.isoformat()
            ]
            entries = {
                item["entry_date"]: self._entry_dict(item, habit["type"])
                for item in visible_rows
            }
            today_entry = next(
                (item for item in rows if item["entry_date"] == end_date.isoformat()),
                None,
            )
            if today_entry is None:
                today_status = "pending"
            elif today_entry["value"] == ENTRY_NO:
                today_status = "missed"
            elif today_entry["value"] == ENTRY_UNKNOWN:
                today_status = "unknown"
            elif today_entry["value"] == ENTRY_SKIP:
                today_status = "skipped"
            else:
                today_status = "completed"
            matched_total += 1
            if today_status in {"completed", "skipped"}:
                matched_completed += 1
            if status == "completed" and today_status not in {"completed", "skipped"}:
                continue
            if status == "pending" and today_status != "pending":
                continue
            if status == "archived" and not habit["archived"]:
                continue
            if hide_completed and today_status in {"completed", "skipped"}:
                continue
            if hide_entered and today_entry is not None:
                continue
            completed_dates = [
                item["entry_date"]
                for item in rows
                if item["value"] not in {ENTRY_NO, ENTRY_UNKNOWN}
            ]
            chronological = [
                item["value"] for item in rows if item["entry_date"] <= end_date.isoformat()
            ]
            habit_frequency = HabitFrequency(
                habit["frequency"]["numerator"],
                habit["frequency"]["denominator"],
            )
            score = (
                compute_numerical_strength(
                    chronological,
                    habit_frequency,
                    target_value=habit["target_value"],
                    target_type=habit["target_type"],
                )
                if habit["type"] == "numerical"
                else compute_strength(chronological, habit_frequency)
            )
            completion_days = len(
                [
                    item
                    for item in visible_rows
                    if item["value"] not in {ENTRY_NO, ENTRY_UNKNOWN}
                ]
            )
            best = self._best_streaks(completed_dates)
            items.append(
                {
                    **habit,
                    "entries": entries,
                    "today_status": today_status,
                    "score": round(score * 100, 1),
                    "current_streak": compute_streak(
                        [date.fromisoformat(value) for value in completed_dates],
                        end_date,
                    ),
                    "best_streak": best[0]["length"] if best else 0,
                    "completion_rate": round(completion_days / max(1, days) * 100, 1),
                    "notes_today": today_entry["notes"] if today_entry is not None else "",
                }
            )

        sorters = {
            "name": lambda item: item["name"].casefold(),
            "color": lambda item: item["color"],
            "score": lambda item: item["score"],
            "status": lambda item: item["today_status"],
        }
        if sort in sorters:
            items.sort(key=sorters[sort], reverse=sort in {"score", "status"})
        categories = sorted({item["category"] for item in items if item["category"]})
        return {
            "days": days,
            "start": start_date.isoformat(),
            "end": end_date.isoformat(),
            "items": items,
            "categories": categories,
            "total": len(items),
            "matched_total": matched_total,
            "matched_completed": matched_completed,
        }

    def habit_detail(
        self,
        user: AuthUser,
        habit_id: str,
        *,
        end: str | None = None,
    ) -> dict[str, Any]:
        habit = self.get_habit(user, habit_id)
        end_date = date.fromisoformat(_date(end))
        owner = _owner(user)
        with self._connect() as db:
            rows = [
                item
                for item in db.execute(
                    "SELECT * FROM life_habit_entries WHERE owner_id=? AND habit_id=? "
                    "AND entry_date<=? ORDER BY entry_date",
                    (owner, habit_id, end_date.isoformat()),
                ).fetchall()
            ]
        values = [item["value"] for item in rows]
        frequency = HabitFrequency(
            habit["frequency"]["numerator"], habit["frequency"]["denominator"]
        )
        def score_for(sequence: list[int]) -> float:
            return (
                compute_numerical_strength(
                    sequence,
                    frequency,
                    target_value=habit["target_value"],
                    target_type=habit["target_type"],
                )
                if habit["type"] == "numerical"
                else compute_strength(sequence, frequency)
            )

        current_score = score_for(values)
        month_values = [
            item["value"]
            for item in rows
            if item["entry_date"] <= (end_date - timedelta(days=30)).isoformat()
        ]
        year_values = [
            item["value"]
            for item in rows
            if item["entry_date"] <= (end_date - timedelta(days=365)).isoformat()
        ]
        month_score = score_for(month_values)
        year_score = score_for(year_values)
        completed_dates = [
            item["entry_date"] for item in rows if item["value"] not in {ENTRY_NO, ENTRY_UNKNOWN}
        ]
        streaks = self._best_streaks(completed_dates)
        history = [
            {
                "date": item["entry_date"],
                "value": item["value"],
                "state": self._entry_state(item["value"]),
                "numeric_value": (
                    round(item["value"] / 1000, 3)
                    if habit["type"] == "numerical" and item["value"] > 3
                    else None
                ),
                "notes": item["notes"],
                "completed": item["value"] not in {ENTRY_NO, ENTRY_UNKNOWN},
            }
            for item in rows
        ]
        score_series = []
        running: list[int] = []
        for item in rows:
            running.append(item["value"])
            score_series.append(
                {"date": item["entry_date"], "value": round(score_for(running) * 100, 2)}
            )
        monthly: dict[str, float] = {}
        weekday_frequency = [0.0] * 7
        for item in rows:
            if item["value"] in {ENTRY_NO, ENTRY_UNKNOWN}:
                continue
            month_key = item["entry_date"][:7]
            increment = item["value"] / 1000 if habit["type"] == "numerical" and item["value"] > 3 else 1
            monthly[month_key] = monthly.get(month_key, 0) + increment
            weekday_frequency[date.fromisoformat(item["entry_date"]).weekday()] += increment
        targets = []
        for label, period_days in (("day", 1), ("week", 7), ("month", 30), ("quarter", 91), ("year", 365)):
            start_date = end_date - timedelta(days=period_days - 1)
            period_rows = [
                item for item in rows if item["entry_date"] >= start_date.isoformat()
            ]
            if habit["type"] == "numerical":
                actual = sum(
                    item["value"] / 1000 for item in period_rows if item["value"] > 3
                )
                target = habit["target_value"] * period_days / max(1, frequency.denominator)
            else:
                actual = len(
                    [
                        item
                        for item in period_rows
                        if item["value"] not in {ENTRY_NO, ENTRY_UNKNOWN}
                    ]
                )
                target = frequency.numerator * period_days / frequency.denominator
            targets.append(
                {
                    "period": label,
                    "value": round(actual, 2),
                    "target": round(target, 2),
                }
            )
        return {
            "habit": habit,
            "overview": {
                "score": round(current_score * 100, 1),
                "month_diff": round((current_score - month_score) * 100, 1),
                "year_diff": round((current_score - year_score) * 100, 1),
                "total_completions": len(
                    [item for item in rows if item["value"] not in {ENTRY_NO, ENTRY_UNKNOWN, ENTRY_SKIP}]
                ),
                "current_streak": compute_streak(
                    [date.fromisoformat(value) for value in completed_dates], end_date
                ),
            },
            "targets": targets,
            "scores": score_series,
            "bars": [
                {"period": key, "value": round(value, 2)}
                for key, value in sorted(monthly.items())
            ],
            "history": history,
            "streaks": streaks[:10],
            "weekday_frequency": weekday_frequency,
        }

    def delete_habit(self, user: AuthUser, habit_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM life_habits WHERE id = ? AND owner_id = ?",
                (habit_id, _owner(user)),
            )
        return cursor.rowcount > 0

    def toggle_checkin(
        self,
        user: AuthUser,
        *,
        habit_id: str,
        checkin_date: str,
        note: str = "",
    ) -> dict[str, Any]:
        owner = _owner(user)
        normalized_date = _date(checkin_date)
        with self._connect() as db:
            habit = db.execute(
                "SELECT id FROM life_habits WHERE id = ? AND owner_id = ?",
                (habit_id, owner),
            ).fetchone()
            if habit is None:
                raise LifeError("打卡项不存在", code="habit_not_found", status_code=404)
            existing = db.execute(
                "SELECT habit_id FROM life_checkins WHERE habit_id = ? AND checkin_date = ?",
                (habit_id, normalized_date),
            ).fetchone()
            if existing:
                db.execute(
                    "DELETE FROM life_checkins WHERE habit_id = ? AND checkin_date = ?",
                    (habit_id, normalized_date),
                )
                return {"active": False, "habit_id": habit_id, "date": normalized_date}
            db.execute(
                """
                INSERT INTO life_checkins(habit_id, owner_id, checkin_date, note, updated_at)
                VALUES(?, ?, ?, ?, ?)
                """,
                (habit_id, owner, normalized_date, note[:500], _now()),
            )
            return {
                "active": True,
                "habit_id": habit_id,
                "date": normalized_date,
                "note": note[:500],
            }

    # ---------------------------------------------------------------- fitness
    def _fitness_payload(self, db: Any, owner: str) -> dict[str, Any]:
        today = date.today()
        start = (today - timedelta(days=29)).isoformat()
        rows = [dict(row) for row in db.execute(
            "SELECT * FROM life_fitness WHERE owner_id = ? AND occurred_on >= ? "
            "ORDER BY occurred_on DESC, created_at DESC LIMIT 100",
            (owner, start),
        ).fetchall()]
        active_dates = sorted({row["occurred_on"] for row in rows}, reverse=True)
        return {
            "items": rows,
            "today_minutes": sum(
                row["minutes"] for row in rows if row["occurred_on"] == today.isoformat()
            ),
            "total_minutes": sum(row["minutes"] for row in rows),
            "sessions": len(rows),
            "active_days": len(active_dates),
            "streak": self._streak(active_dates),
        }

    def fitness(self, user: AuthUser) -> dict[str, Any]:
        with self._connect() as db:
            return self._fitness_payload(db, _owner(user))

    def create_fitness(self, user: AuthUser, payload: dict[str, Any]) -> dict[str, Any]:
        minutes = int(payload.get("minutes") or 0)
        if minutes < 1 or minutes > 1440:
            raise LifeError("运动时长应在 1–1440 分钟之间", code="invalid_minutes", status_code=422)
        item = {
            "id": _id("fitness"),
            "owner_id": _owner(user),
            "occurred_on": _date(payload.get("occurred_on")),
            "activity": _clean_text(payload.get("activity"), 60) or "运动",
            "minutes": minutes,
            "intensity": payload.get("intensity") or "中",
            "note": _clean_text(payload.get("note"), 1000),
            "created_at": _now(),
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO life_fitness
                    (id, owner_id, occurred_on, activity, minutes, intensity, note, created_at)
                VALUES
                    (:id, :owner_id, :occurred_on, :activity, :minutes, :intensity, :note, :created_at)
                """,
                item,
            )
        return item

    def delete_fitness(self, user: AuthUser, item_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM life_fitness WHERE id = ? AND owner_id = ?",
                (item_id, _owner(user)),
            )
        return cursor.rowcount > 0

    # ---------------------------------------------------------------- finance
    def finance(self, user: AuthUser, month: str | None = None) -> dict[str, Any]:
        owner = _owner(user)
        normalized = _month(month)
        with self._connect() as db:
            rows = [dict(row) for row in db.execute(
                "SELECT * FROM life_transactions "
                "WHERE owner_id = ? AND substr(occurred_on, 1, 7) = ? "
                "ORDER BY occurred_on DESC, created_at DESC LIMIT 300",
                (owner, normalized),
            ).fetchall()]
            budget = db.execute(
                "SELECT monthly_limit_cents FROM life_budgets WHERE owner_id = ?",
                (owner,),
            ).fetchone()
        for row in rows:
            row["amount"] = round(row.pop("amount_cents") / 100, 2)
        income = round(sum(row["amount"] for row in rows if row["kind"] == "income"), 2)
        expense = round(sum(row["amount"] for row in rows if row["kind"] == "expense"), 2)
        category_totals: dict[str, float] = {}
        for row in rows:
            if row["kind"] == "expense":
                category_totals[row["category"]] = round(
                    category_totals.get(row["category"], 0) + row["amount"], 2
                )
        return {
            "month": normalized,
            "items": rows,
            "income": income,
            "expense": expense,
            "balance": round(income - expense, 2),
            "monthly_limit": (
                round(budget[0] / 100, 2) if budget is not None else None
            ),
            "budget_remaining": (
                round(budget[0] / 100 - expense, 2) if budget is not None else None
            ),
            "category_totals": [
                {"category": key, "amount": value}
                for key, value in sorted(
                    category_totals.items(), key=lambda item: item[1], reverse=True
                )
            ],
        }

    def create_transaction(self, user: AuthUser, payload: dict[str, Any]) -> dict[str, Any]:
        kind = payload.get("kind")
        if kind not in {"income", "expense"}:
            raise LifeError("收支类型无效", code="invalid_transaction_kind", status_code=422)
        amount = _money(float(payload.get("amount") or 0))
        if amount < 1 or amount > 100_000_000_00:
            raise LifeError("金额应在 0.01–100000000 元之间", code="invalid_amount", status_code=422)
        item = {
            "id": _id("transaction"),
            "owner_id": _owner(user),
            "occurred_on": _date(payload.get("occurred_on")),
            "kind": kind,
            "amount_cents": amount,
            "category": _clean_text(payload.get("category"), 50) or "其他",
            "note": _clean_text(payload.get("note"), 1000),
            "created_at": _now(),
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO life_transactions
                    (id, owner_id, occurred_on, kind, amount_cents, category, note, created_at)
                VALUES
                    (:id, :owner_id, :occurred_on, :kind, :amount_cents, :category, :note, :created_at)
                """,
                item,
            )
        item["amount"] = round(item.pop("amount_cents") / 100, 2)
        return item

    def delete_transaction(self, user: AuthUser, item_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM life_transactions WHERE id = ? AND owner_id = ?",
                (item_id, _owner(user)),
            )
        return cursor.rowcount > 0

    def set_budget(self, user: AuthUser, monthly_limit: float) -> dict[str, Any]:
        cents = _money(monthly_limit)
        if cents < 0 or cents > 100_000_000_00:
            raise LifeError("预算金额无效", code="invalid_budget", status_code=422)
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO life_budgets(owner_id, monthly_limit_cents, updated_at)
                VALUES(?, ?, ?)
                ON CONFLICT(owner_id) DO UPDATE SET
                    monthly_limit_cents = excluded.monthly_limit_cents,
                    updated_at = excluded.updated_at
                """,
                (_owner(user), cents, _now()),
            )
        return {"monthly_limit": round(cents / 100, 2)}

    # ------------------------------------------------------------------- mood
    def moods(self, user: AuthUser, days: int = 30) -> dict[str, Any]:
        days = max(7, min(int(days), 366))
        start = (date.today() - timedelta(days=days - 1)).isoformat()
        with self._connect() as db:
            rows = [dict(row) for row in db.execute(
                "SELECT mood_date, mood, energy, sleep_hours, note, tags_json, updated_at "
                "FROM life_moods WHERE owner_id = ? AND mood_date >= ? "
                "ORDER BY mood_date DESC",
                (_owner(user), start),
            ).fetchall()]
        for row in rows:
            try:
                row["tags"] = json.loads(row.pop("tags_json") or "[]")
            except json.JSONDecodeError:
                row["tags"] = []
        values = [row["mood"] for row in rows]
        return {
            "items": rows,
            "average_mood": round(sum(values) / len(values), 1) if values else None,
            "average_energy": (
                round(sum(row["energy"] for row in rows) / len(rows), 1)
                if rows else None
            ),
            "today": next(
                (row for row in rows if row["mood_date"] == _today()), None
            ),
        }

    def upsert_mood(self, user: AuthUser, payload: dict[str, Any]) -> dict[str, Any]:
        mood = int(payload.get("mood") or 0)
        energy = int(payload.get("energy") or 0)
        if mood not in range(1, 6) or energy not in range(1, 6):
            raise LifeError("心情和能量应为 1–5", code="invalid_mood", status_code=422)
        sleep_raw = payload.get("sleep_hours")
        sleep_hours = None if sleep_raw in (None, "") else float(sleep_raw)
        if sleep_hours is not None and not 0 <= sleep_hours <= 24:
            raise LifeError("睡眠时长应在 0–24 小时之间", code="invalid_sleep", status_code=422)
        tags = payload.get("tags") or []
        if isinstance(tags, str):
            tags = [item.strip() for item in re.split(r"[,，\s]+", tags) if item.strip()]
        tags = [str(item)[:30] for item in tags][:8]
        item = {
            "owner_id": _owner(user),
            "mood_date": _date(payload.get("mood_date")),
            "mood": mood,
            "energy": energy,
            "sleep_hours": sleep_hours,
            "note": _clean_text(payload.get("note"), 3000),
            "tags_json": json.dumps(tags, ensure_ascii=False),
            "updated_at": _now(),
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO life_moods
                    (owner_id, mood_date, mood, energy, sleep_hours, note, tags_json, updated_at)
                VALUES
                    (:owner_id, :mood_date, :mood, :energy, :sleep_hours, :note, :tags_json, :updated_at)
                ON CONFLICT(owner_id, mood_date) DO UPDATE SET
                    mood = excluded.mood,
                    energy = excluded.energy,
                    sleep_hours = excluded.sleep_hours,
                    note = excluded.note,
                    tags_json = excluded.tags_json,
                    updated_at = excluded.updated_at
                """,
                item,
            )
        item["tags"] = tags
        item.pop("tags_json", None)
        return item

    # ----------------------------------------------------------------- trends
    @staticmethod
    def _parse_feed(source: str, url: str) -> dict[str, Any]:
        response = httpx.get(
            url,
            timeout=8,
            follow_redirects=True,
            headers={
                "User-Agent": "NovaFlow-LifeRSS/1.0",
                "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml",
            },
        )
        response.raise_for_status()
        if len(response.content) > 2_000_000:
            raise ValueError("feed_too_large")
        root = ET.fromstring(response.content)
        nodes = root.findall(".//item")
        if not nodes:
            nodes = root.findall(".//{*}entry")
        items: list[dict[str, str]] = []
        for node in nodes[:30]:
            title = _clean_text(
                node.findtext("title") or node.findtext("{*}title"), 180
            )
            link = _clean_text(
                node.findtext("link") or node.findtext("{*}link"), 500
            )
            if not link:
                link_node = node.find("{*}link")
                link = str(link_node.get("href") if link_node is not None else "")[:500]
            published = _parse_time(
                node.findtext("pubDate")
                or node.findtext("{*}published")
                or node.findtext("{*}updated")
            )
            if title and link.startswith(("https://", "http://")):
                items.append({
                    "title": title,
                    "url": link,
                    "source": source,
                    "published_at": published,
                })
        return {"source": source, "url": url, "items": items, "error": ""}

    def news(self, *, force: bool = False) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        with self._news_lock:
            age = now.timestamp() - self._news_cached_at
            if self._news_cache is not None and age < 900 and not force:
                return {**self._news_cache, "cached": True}
            results: list[dict[str, Any]] = []
            with ThreadPoolExecutor(max_workers=len(FEEDS)) as pool:
                futures = {
                    pool.submit(self._parse_feed, source, url): (source, url)
                    for source, url in FEEDS
                }
                for future in as_completed(futures):
                    source, url = futures[future]
                    try:
                        results.append(future.result())
                    except Exception as exc:
                        results.append({
                            "source": source,
                            "url": url,
                            "items": [],
                            "error": str(exc)[:180],
                        })
        seen: set[str] = set()
        items: list[dict[str, str]] = []
        for result in results:
            for item in result["items"]:
                key = item["url"] or item["title"]
                if key in seen:
                    continue
                seen.add(key)
                items.append(item)
        items.sort(key=lambda item: item.get("published_at", ""), reverse=True)
        payload = {
            "items": items[:80],
            "sources": [
                {
                    "name": result["source"],
                    "url": result["url"],
                    "count": len(result["items"]),
                    "error": result["error"],
                }
                for result in sorted(results, key=lambda item: item["source"])
            ],
            "fetched_at": now.isoformat(timespec="seconds"),
            "cached": False,
        }
        self._news_cache = payload
        self._news_cached_at = now.timestamp()
        return payload

    def trends(self, user: AuthUser, *, force: bool = False) -> dict[str, Any]:
        feed = self.news(force=force)
        owner = _owner(user)
        with self._connect() as db:
            saved = [dict(row) for row in db.execute(
                "SELECT * FROM life_saved_topics WHERE owner_id = ? "
                "ORDER BY saved_at DESC LIMIT 50",
                (owner,),
            ).fetchall()]
        saved_urls = {row["url"]: row["id"] for row in saved}
        items = [
            {
                **item,
                "saved": item["url"] in saved_urls,
                "saved_id": saved_urls.get(item["url"], ""),
            }
            for item in feed["items"][:12]
        ]
        return {
            "items": items,
            "saved": saved,
            "sources": feed["sources"],
            "fetched_at": feed["fetched_at"],
            "cached": feed["cached"],
        }

    def save_topic(self, user: AuthUser, payload: dict[str, Any]) -> dict[str, Any]:
        title = _clean_text(payload.get("title"), 180)
        url = str(payload.get("url") or "").strip()[:500]
        if not title or not url.startswith(("https://", "http://")):
            raise LifeError("热点标题或链接无效", code="invalid_topic", status_code=422)
        item = {
            "id": _id("topic"),
            "owner_id": _owner(user),
            "title": title,
            "url": url,
            "source": _clean_text(payload.get("source"), 80),
            "published_at": str(payload.get("published_at") or "")[:64],
            "saved_at": _now(),
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT OR IGNORE INTO life_saved_topics
                    (id, owner_id, title, url, source, published_at, saved_at)
                VALUES
                    (:id, :owner_id, :title, :url, :source, :published_at, :saved_at)
                """,
                item,
            )
        return item

    def delete_saved_topic(self, user: AuthUser, item_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM life_saved_topics WHERE id = ? AND owner_id = ?",
                (item_id, _owner(user)),
            )
        return cursor.rowcount > 0

    # ------------------------------------------------------------------ shows
    def shows(self, user: AuthUser) -> dict[str, Any]:
        with self._connect() as db:
            rows = [dict(row) for row in db.execute(
                "SELECT * FROM life_shows WHERE owner_id = ? "
                "ORDER BY CASE status "
                "WHEN 'watching' THEN 0 WHEN 'want' THEN 1 "
                "WHEN 'finished' THEN 2 ELSE 3 END, updated_at DESC",
                (_owner(user),),
            ).fetchall()]
        return {
            "items": rows,
            "watching": sum(row["status"] == "watching" for row in rows),
            "finished": sum(row["status"] == "finished" for row in rows),
            "want": sum(row["status"] == "want" for row in rows),
        }

    def create_show(self, user: AuthUser, payload: dict[str, Any]) -> dict[str, Any]:
        title = _clean_text(payload.get("title"), 160)
        if not title:
            raise LifeError("剧名不能为空", code="show_title_required", status_code=422)
        status = payload.get("status")
        if status not in {"want", "watching", "finished", "dropped"}:
            raise LifeError("追剧状态无效", code="invalid_show_status", status_code=422)
        current = int(payload.get("progress_current") or 0)
        total_raw = payload.get("progress_total")
        total = None if total_raw in (None, "") else int(total_raw)
        if current < 0 or (total is not None and total < 0):
            raise LifeError("观看进度不能为负数", code="invalid_progress", status_code=422)
        rating_raw = payload.get("rating")
        rating = None if rating_raw in (None, "") else int(rating_raw)
        if rating is not None and rating not in range(1, 6):
            raise LifeError("评分应为 1–5", code="invalid_rating", status_code=422)
        now = _now()
        item = {
            "id": _id("show"),
            "owner_id": _owner(user),
            "title": title,
            "kind": payload.get("kind") or "剧集",
            "status": status,
            "progress_current": current,
            "progress_total": total,
            "platform": _clean_text(payload.get("platform"), 80),
            "rating": rating,
            "note": _clean_text(payload.get("note"), 2000),
            "created_at": now,
            "updated_at": now,
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO life_shows
                    (id, owner_id, title, kind, status, progress_current, progress_total,
                     platform, rating, note, created_at, updated_at)
                VALUES
                    (:id, :owner_id, :title, :kind, :status, :progress_current, :progress_total,
                     :platform, :rating, :note, :created_at, :updated_at)
                """,
                item,
            )
        return item

    def delete_show(self, user: AuthUser, item_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM life_shows WHERE id = ? AND owner_id = ?",
                (item_id, _owner(user)),
            )
        return cursor.rowcount > 0

    def update_show(
        self,
        user: AuthUser,
        item_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        owner = _owner(user)
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM life_shows WHERE id = ? AND owner_id = ?",
                (item_id, owner),
            ).fetchone()
            if row is None:
                raise LifeError("追剧记录不存在", code="show_not_found", status_code=404)
            current = payload.get("progress_current")
            current = row["progress_current"] if current is None else int(current)
            total_raw = payload.get("progress_total", row["progress_total"])
            total = None if total_raw in (None, "") else int(total_raw)
            status = payload.get("status") or row["status"]
            if status not in {"want", "watching", "finished", "dropped"}:
                raise LifeError("追剧状态无效", code="invalid_show_status", status_code=422)
            if current < 0 or (total is not None and total < 0):
                raise LifeError("观看进度不能为负数", code="invalid_progress", status_code=422)
            if total is not None and total and current > total:
                current = total
            rating_raw = payload.get("rating", row["rating"])
            rating = None if rating_raw in (None, "") else int(rating_raw)
            if rating is not None and rating not in range(1, 6):
                raise LifeError("评分应为 1–5", code="invalid_rating", status_code=422)
            db.execute(
                """
                UPDATE life_shows SET
                    progress_current = ?, progress_total = ?, status = ?,
                    rating = ?, note = ?, updated_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (
                    current,
                    total,
                    status,
                    rating,
                    _clean_text(payload.get("note", row["note"]), 2000),
                    _now(),
                    item_id,
                    owner,
                ),
            )
            updated = db.execute(
                "SELECT * FROM life_shows WHERE id = ? AND owner_id = ?",
                (item_id, owner),
            ).fetchone()
        return dict(updated)
