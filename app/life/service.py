"""Local-first life workspace storage and aggregation."""

from __future__ import annotations

import calendar
import json
import re
import threading
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Iterator
from uuid import uuid4

import httpx

from app.auth.models import AuthUser


SCHEMA = """
CREATE TABLE IF NOT EXISTS life_schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS life_habits (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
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

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._news_lock = threading.Lock()
        self._news_cache: dict[str, Any] | None = None
        self._news_cached_at = 0.0
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[Any]:
        import sqlite3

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
                "VALUES('schema_version', '1')"
            )

    # --------------------------------------------------------------- overview
    def overview(self, user: AuthUser) -> dict[str, Any]:
        owner = _owner(user)
        today = _today()
        month = today[:7]
        with self._connect() as db:
            habit_count = db.execute(
                "SELECT COUNT(*) FROM life_habits WHERE owner_id = ?", (owner,)
            ).fetchone()[0]
            checkin_count = db.execute(
                """
                SELECT COUNT(*) FROM life_checkins c
                JOIN life_habits h ON h.id = c.habit_id
                WHERE c.owner_id = ? AND c.checkin_date = ? AND h.owner_id = ?
                """,
                (owner, today, owner),
            ).fetchone()[0]
            fitness_row = db.execute(
                "SELECT COALESCE(SUM(minutes), 0), COUNT(*) FROM life_fitness "
                "WHERE owner_id = ? AND occurred_on = ?",
                (owner, today),
            ).fetchone()
            finance_row = db.execute(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN kind = 'income' THEN amount_cents ELSE 0 END), 0),
                    COALESCE(SUM(CASE WHEN kind = 'expense' THEN amount_cents ELSE 0 END), 0)
                FROM life_transactions
                WHERE owner_id = ? AND substr(occurred_on, 1, 7) = ?
                """,
                (owner, month),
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
        income = finance_row[0] / 100
        expense = finance_row[1] / 100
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
