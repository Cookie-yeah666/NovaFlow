"""Persistence for the NovaFlow growth archive.

The growth module is additive: it stores normalized events and user-managed
growth objects, while source records remain in their owning modules.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable


LOCAL_TZ = timezone(timedelta(hours=8))


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def local_date(value: str | datetime | None) -> str:
    if value is None:
        moment = datetime.now(timezone.utc)
    elif isinstance(value, datetime):
        moment = value
    else:
        text = str(value).strip()
        if not text:
            moment = datetime.now(timezone.utc)
        else:
            try:
                moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
            except ValueError:
                try:
                    moment = datetime.fromisoformat(text[:10])
                except ValueError:
                    moment = datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(LOCAL_TZ).date().isoformat()


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _json_load(value: str | None, fallback: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return fallback


def _row(value: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(value) if value is not None else None


class GrowthStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 15000")
        return connection

    def _init_schema(self) -> None:
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS learning_events (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    source_module TEXT NOT NULL,
                    source_record_id TEXT NOT NULL,
                    source_key TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    occurred_at TEXT NOT NULL,
                    local_date TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    valid INTEGER NOT NULL DEFAULT 1,
                    source_deleted INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(owner_id, source_key)
                );
                CREATE INDEX IF NOT EXISTS idx_learning_events_owner_time
                    ON learning_events(owner_id, occurred_at DESC);
                CREATE INDEX IF NOT EXISTS idx_learning_events_owner_date
                    ON learning_events(owner_id, local_date);
                CREATE INDEX IF NOT EXISTS idx_learning_events_owner_type
                    ON learning_events(owner_id, event_type, occurred_at DESC);
                CREATE INDEX IF NOT EXISTS idx_learning_events_source
                    ON learning_events(owner_id, source_module, source_record_id);

                CREATE TABLE IF NOT EXISTS xp_rules (
                    event_type TEXT PRIMARY KEY,
                    xp_amount INTEGER NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    active INTEGER NOT NULL DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS xp_transactions (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    amount INTEGER NOT NULL,
                    transaction_type TEXT NOT NULL,
                    source_key TEXT NOT NULL,
                    rule_key TEXT NOT NULL,
                    event_id TEXT,
                    reason TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    UNIQUE(owner_id, source_key, transaction_type)
                );
                CREATE INDEX IF NOT EXISTS idx_xp_transactions_owner
                    ON xp_transactions(owner_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS achievement_definitions (
                    achievement_key TEXT PRIMARY KEY,
                    category TEXT NOT NULL,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL,
                    metric TEXT NOT NULL,
                    target_value INTEGER NOT NULL,
                    unit TEXT NOT NULL DEFAULT '',
                    xp_reward INTEGER NOT NULL DEFAULT 0,
                    icon TEXT NOT NULL DEFAULT '',
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    active INTEGER NOT NULL DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS user_achievements (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    achievement_key TEXT NOT NULL,
                    unlocked_at TEXT NOT NULL,
                    reason TEXT NOT NULL DEFAULT '',
                    source_event_id TEXT,
                    xp_awarded INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(owner_id, achievement_key),
                    FOREIGN KEY(achievement_key)
                        REFERENCES achievement_definitions(achievement_key)
                );
                CREATE INDEX IF NOT EXISTS idx_user_achievements_owner
                    ON user_achievements(owner_id, unlocked_at DESC);

                CREATE TABLE IF NOT EXISTS user_learning_goals (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    metric TEXT NOT NULL,
                    goal_kind TEXT NOT NULL DEFAULT 'metric',
                    subject TEXT NOT NULL DEFAULT '',
                    knowledge_point TEXT NOT NULL DEFAULT '',
                    period_type TEXT NOT NULL,
                    range_start TEXT NOT NULL,
                    range_end TEXT NOT NULL,
                    target_value INTEGER NOT NULL,
                    min_samples INTEGER NOT NULL DEFAULT 0,
                    capability_target REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'active',
                    completed_at TEXT,
                    reward_xp INTEGER NOT NULL DEFAULT 15,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_learning_goals_owner
                    ON user_learning_goals(owner_id, status, range_end);
                CREATE TABLE IF NOT EXISTS portfolio_items (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    source_module TEXT NOT NULL,
                    source_record_id TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    source_title TEXT NOT NULL,
                    display_title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    related_task_id TEXT NOT NULL DEFAULT '',
                    is_private INTEGER NOT NULL DEFAULT 1,
                    is_favorite INTEGER NOT NULL DEFAULT 0,
                    is_pinned INTEGER NOT NULL DEFAULT 0,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    business_created_at TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(owner_id, source_module, source_record_id)
                );
                CREATE INDEX IF NOT EXISTS idx_portfolio_items_owner
                    ON portfolio_items(owner_id, is_pinned DESC, sort_order, updated_at DESC);
                CREATE TABLE IF NOT EXISTS knowledge_self_assessments (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    subject TEXT NOT NULL DEFAULT '',
                    knowledge_point TEXT NOT NULL,
                    assessment TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_knowledge_self_assessment_point
                    ON knowledge_self_assessments(
                        owner_id, subject, knowledge_point, created_at DESC
                    );

                CREATE TABLE IF NOT EXISTS learning_reports (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    report_type TEXT NOT NULL,
                    range_start TEXT NOT NULL,
                    range_end TEXT NOT NULL,
                    markdown TEXT NOT NULL,
                    stats_json TEXT NOT NULL DEFAULT '{}',
                    user_reflection TEXT NOT NULL DEFAULT '',
                    generated_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_learning_reports_owner
                    ON learning_reports(owner_id, generated_at DESC);

                CREATE TABLE IF NOT EXISTS report_sources (
                    id TEXT PRIMARY KEY,
                    report_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    source_module TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    source_record_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    FOREIGN KEY(report_id) REFERENCES learning_reports(id)
                        ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_report_sources_report
                    ON report_sources(report_id, owner_id);
                CREATE INDEX IF NOT EXISTS idx_report_sources_owner_time
                    ON report_sources(owner_id, report_id, occurred_at);

                CREATE TABLE IF NOT EXISTS growth_recommendations (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    dedupe_key TEXT NOT NULL,
                    rule_type TEXT NOT NULL,
                    subject TEXT NOT NULL DEFAULT '',
                    knowledge_point TEXT NOT NULL DEFAULT '',
                    goal_id TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    evidence_summary TEXT NOT NULL,
                    evidence_json TEXT NOT NULL DEFAULT '{}',
                    action_type TEXT NOT NULL,
                    action_title TEXT NOT NULL,
                    target_module TEXT NOT NULL,
                    target_record_id TEXT NOT NULL DEFAULT '',
                    target_url TEXT NOT NULL,
                    completion_condition TEXT NOT NULL,
                    priority_score REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'new',
                    user_action_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(owner_id, dedupe_key)
                );
                CREATE INDEX IF NOT EXISTS idx_growth_recommendations_owner
                    ON growth_recommendations(
                        owner_id, status, priority_score DESC, updated_at DESC
                    );
                CREATE INDEX IF NOT EXISTS idx_growth_recommendations_point
                    ON growth_recommendations(
                        owner_id, subject, knowledge_point, status
                    );

                CREATE TABLE IF NOT EXISTS growth_learning_actions (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    recommendation_id TEXT NOT NULL,
                    goal_id TEXT NOT NULL DEFAULT '',
                    subject TEXT NOT NULL DEFAULT '',
                    knowledge_point TEXT NOT NULL DEFAULT '',
                    action_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    target_module TEXT NOT NULL,
                    target_record_id TEXT NOT NULL DEFAULT '',
                    target_url TEXT NOT NULL,
                    completion_condition TEXT NOT NULL,
                    baseline_evidence_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'in_progress',
                    completion_source TEXT NOT NULL DEFAULT '',
                    completion_evidence_json TEXT NOT NULL DEFAULT '{}',
                    started_at TEXT NOT NULL,
                    completed_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(owner_id, recommendation_id)
                );
                CREATE INDEX IF NOT EXISTS idx_growth_learning_actions_owner
                    ON growth_learning_actions(
                        owner_id, status, updated_at DESC
                    );
                CREATE INDEX IF NOT EXISTS idx_growth_learning_actions_point
                    ON growth_learning_actions(
                        owner_id, subject, knowledge_point, status
                    );

                CREATE TABLE IF NOT EXISTS growth_goal_history (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    goal_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    detail_json TEXT NOT NULL DEFAULT '{}',
                    snapshot_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_growth_goal_history_goal
                    ON growth_goal_history(owner_id, goal_id, created_at DESC);
                """
            )
            goal_columns = {
                row[1]
                for row in db.execute(
                    "PRAGMA table_info(user_learning_goals)"
                ).fetchall()
            }
            for column, ddl in {
                "goal_kind": "TEXT NOT NULL DEFAULT 'metric'",
                "subject": "TEXT NOT NULL DEFAULT ''",
                "knowledge_point": "TEXT NOT NULL DEFAULT ''",
                "min_samples": "INTEGER NOT NULL DEFAULT 0",
                "capability_target": "REAL NOT NULL DEFAULT 0",
            }.items():
                if column not in goal_columns:
                    db.execute(
                        f"ALTER TABLE user_learning_goals ADD COLUMN {column} {ddl}"
                    )
            portfolio_columns = {
                row[1]
                for row in db.execute(
                    "PRAGMA table_info(portfolio_items)"
                ).fetchall()
            }
            if "business_created_at" not in portfolio_columns:
                db.execute(
                    "ALTER TABLE portfolio_items "
                    "ADD COLUMN business_created_at TEXT NOT NULL DEFAULT ''"
                )
            db.execute(
                "UPDATE portfolio_items SET business_created_at = created_at "
                "WHERE business_created_at = ''"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_learning_goals_knowledge "
                "ON user_learning_goals("
                "owner_id, goal_kind, subject, knowledge_point)"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_portfolio_items_date "
                "ON portfolio_items(owner_id, business_created_at DESC)"
            )
            rules = (
                ("resource_read", 5, "首次阅读一份资料"),
                ("note_created", 5, "新增一份有效笔记"),
                ("task_completed", 10, "完成一项学习任务"),
                ("exercise_submitted", 3, "完成一次有效练习"),
                ("mistake_reviewed", 5, "修复一道错题"),
                ("focus_session_completed", 5, "完成一次有效专注"),
                ("analysis_completed", 10, "完成一次实验或科学分析"),
                ("goal_completed", 15, "完成一个成长目标"),
                ("achievement_unlocked", 0, "解锁成就"),
                ("project_completed", 15, "完成一个有成果的项目"),
            )
            db.executemany(
                "INSERT OR IGNORE INTO xp_rules(event_type, xp_amount, description) "
                "VALUES (?, ?, ?)",
                rules,
            )
            definitions = (
                ("first_read", "exploration", "初次阅读", "完成第一份资料的有效阅读", "reading_documents", 1, "份资料", 10, "book", 101),
                ("resource_explorer", "exploration", "资料探索者", "阅读 10 份不同资料", "reading_documents", 10, "份资料", 30, "book", 102),
                ("note_collector", "exploration", "资料收藏家", "沉淀 5 份可回查的学习笔记", "note_count", 5, "份笔记", 20, "pen", 103),
                ("cross_domain", "exploration", "跨领域探索者", "在学习证据中覆盖 2 个领域", "domain_count", 2, "个领域", 30, "spark", 104),
                ("learning_seed", "persistence", "学习新芽", "产生第一个有效学习日", "active_days", 1, "天", 10, "calendar", 201),
                ("three_day_streak", "persistence", "三日同行", "连续学习 3 天", "longest_streak", 3, "天", 20, "calendar", 202),
                ("seven_day_streak", "persistence", "七日同行", "连续学习 7 天", "longest_streak", 7, "天", 40, "calendar", 203),
                ("monthly_persistence", "persistence", "月度坚持者", "连续学习 30 天", "longest_streak", 30, "天", 100, "calendar", 204),
                ("annual_persistence", "persistence", "年度坚持者", "累计活跃 120 天", "active_days", 120, "天", 200, "calendar", 205),
                ("first_task", "task", "初次通关", "完成第一项学习任务", "tasks_completed", 1, "项任务", 10, "check", 301),
                ("task_adept", "task", "任务达人", "完成 10 项学习任务", "tasks_completed", 10, "项任务", 30, "check", 302),
                ("task_expert", "task", "任务专家", "完成 50 项学习任务", "tasks_completed", 50, "项任务", 80, "check", 303),
                ("project_completer", "task", "项目完成者", "完成一个有真实产出的项目", "projects_completed", 1, "个项目", 40, "folder", 304),
                ("mistake_fixer", "ability", "错题修复师", "修复第一道有记录的错题", "mistakes_fixed", 1, "道错题", 20, "refresh", 401),
                ("mistake_master", "ability", "错题修复专家", "修复 10 道有记录的错题", "mistakes_fixed", 10, "道错题", 50, "refresh", 402),
                ("knowledge_master", "ability", "知识掌握者", "在一个知识点上形成稳定正确证据", "mastered_points", 1, "个知识点", 40, "shield", 403),
                ("deep_learner", "ability", "深度学习者", "累计有效专注 10 小时", "focus_minutes", 600, "分钟", 80, "spark", 404),
                ("experiment_analyst", "ability", "实验分析师", "完成第一次实验或科学分析", "analyses_completed", 1, "次分析", 30, "chart", 405),
                (
                    "independent_explorer",
                    "ability",
                    "独立探索者",
                    "同时涵盖阅读、笔记、练习、任务与实验证据",
                    "exploration_breadth",
                    5,
                    "类证据",
                    60,
                    "compass",
                    406,
                ),
            )
            db.executemany(
                """
                INSERT OR IGNORE INTO achievement_definitions(
                    achievement_key, category, name, description, metric,
                    target_value, unit, xp_reward, icon, sort_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                definitions,
            )

    # Events -------------------------------------------------------------
    def upsert_event(
        self,
        owner_id: str,
        *,
        event_type: str,
        source_module: str,
        source_record_id: str,
        title: str,
        description: str,
        occurred_at: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        source_key = f"{source_module}:{event_type}:{source_record_id}"
        now = utc_now()
        existing = None
        with self._connect() as db:
            existing = db.execute(
                "SELECT * FROM learning_events WHERE owner_id = ? AND source_key = ?",
                (owner_id, source_key),
            ).fetchone()
            event_id = existing["id"] if existing else _id("learn-ev")
            values = {
                "id": event_id,
                "owner_id": owner_id,
                "event_type": event_type,
                "source_module": source_module,
                "source_record_id": source_record_id,
                "source_key": source_key,
                "title": str(title)[:180],
                "description": str(description)[:1000],
                "occurred_at": occurred_at or now,
                "local_date": local_date(occurred_at or now),
                "metadata_json": json.dumps(metadata or {}, ensure_ascii=False),
                "created_at": existing["created_at"] if existing else now,
                "updated_at": now,
            }
            db.execute(
                """
                INSERT INTO learning_events(
                    id, owner_id, event_type, source_module, source_record_id,
                    source_key, title, description, occurred_at, local_date,
                    metadata_json, valid, source_deleted, created_at, updated_at
                ) VALUES(
                    :id, :owner_id, :event_type, :source_module, :source_record_id,
                    :source_key, :title, :description, :occurred_at, :local_date,
                    :metadata_json, 1, 0, :created_at, :updated_at
                )
                ON CONFLICT(owner_id, source_key) DO UPDATE SET
                    title = excluded.title,
                    description = excluded.description,
                    occurred_at = excluded.occurred_at,
                    local_date = excluded.local_date,
                    metadata_json = excluded.metadata_json,
                    valid = 1,
                    source_deleted = 0,
                    updated_at = excluded.updated_at
                """,
                values,
            )
            row = db.execute(
                "SELECT * FROM learning_events WHERE id = ? AND owner_id = ?",
                (event_id, owner_id),
            ).fetchone()
        return self.public_event(row or {})

    def reconcile_events(
        self,
        owner_id: str,
        *,
        valid_keys: set[str],
        known_keys: set[str],
        managed_modules: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Invalidate events whose source no longer supports the event."""
        invalidated: list[dict[str, Any]] = []
        now = utc_now()
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM learning_events WHERE owner_id = ? AND valid = 1",
                (owner_id,),
            ).fetchall()
            for row in rows:
                if managed_modules is not None and row["source_module"] not in managed_modules:
                    continue
                if row["source_key"] in valid_keys:
                    continue
                deleted = row["source_key"] not in known_keys
                db.execute(
                    "UPDATE learning_events SET valid = 0, source_deleted = ?, "
                    "updated_at = ? WHERE id = ? AND owner_id = ?",
                    (1 if deleted else 0, now, row["id"], owner_id),
                )
                invalidated.append(self.public_event(row))
        return invalidated

    def list_events(
        self,
        owner_id: str,
        *,
        event_types: Iterable[str] | None = None,
        start: str | None = None,
        end: str | None = None,
        query: str = "",
        limit: int = 20,
        offset: int = 0,
        include_invalid: bool = False,
    ) -> dict[str, Any]:
        where = ["owner_id = ?"]
        params: list[Any] = [owner_id]
        if include_invalid:
            where.append("(valid = 1 OR source_deleted = 1)")
        else:
            where.append("valid = 1")
        clean_types = [item for item in (event_types or []) if item]
        if clean_types:
            where.append(f"event_type IN ({','.join('?' for _ in clean_types)})")
            params.extend(clean_types)
        if start:
            where.append("local_date >= ?")
            params.append(start)
        if end:
            where.append("local_date <= ?")
            params.append(end)
        if query.strip():
            where.append("(title LIKE ? OR description LIKE ? OR source_module LIKE ?)")
            needle = f"%{query.strip()}%"
            params.extend([needle, needle, needle])
        clause = " AND ".join(where)
        with self._connect() as db:
            total = db.execute(
                f"SELECT COUNT(*) AS count FROM learning_events WHERE {clause}",
                params,
            ).fetchone()["count"]
            rows = db.execute(
                f"SELECT * FROM learning_events WHERE {clause} "
                "ORDER BY occurred_at DESC, created_at DESC LIMIT ? OFFSET ?",
                (*params, max(1, min(limit, 100)), max(0, offset)),
            ).fetchall()
        return {
            "items": [self.public_event(row) for row in rows],
            "total": int(total),
            "limit": max(1, min(limit, 100)),
            "offset": max(0, offset),
        }

    def get_event(self, event_id: str, owner_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM learning_events WHERE id = ? AND owner_id = ?",
                (event_id, owner_id),
            ).fetchone()
        return self.public_event(row) if row else None

    def events_between(
        self,
        owner_id: str,
        start: str,
        end: str,
        *,
        include_invalid: bool = False,
    ) -> list[dict[str, Any]]:
        where = [
            "owner_id = ?",
            "local_date >= ?",
            "local_date <= ?",
        ]
        params: list[Any] = [owner_id, start, end]
        if not include_invalid:
            where.append("valid = 1")
        with self._connect() as db:
            rows = db.execute(
                f"SELECT * FROM learning_events WHERE {' AND '.join(where)} "
                "ORDER BY occurred_at, created_at",
                params,
            ).fetchall()
        return [self.public_event(row) for row in rows]

    def all_valid_events(self, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM learning_events WHERE owner_id = ? AND valid = 1 "
                "ORDER BY occurred_at, created_at",
                (owner_id,),
            ).fetchall()
        return [self.public_event(row) for row in rows]

    def events_for_source_keys(
        self,
        owner_id: str,
        source_keys: set[str],
    ) -> list[dict[str, Any]]:
        if not source_keys:
            return []
        rows: list[sqlite3.Row] = []
        values = sorted(source_keys)
        with self._connect() as db:
            for offset in range(0, len(values), 400):
                chunk = values[offset : offset + 400]
                placeholders = ",".join("?" for _ in chunk)
                rows.extend(
                    db.execute(
                        f"SELECT * FROM learning_events WHERE owner_id = ? "
                        f"AND valid = 1 AND source_key IN ({placeholders})",
                        (owner_id, *chunk),
                    ).fetchall()
                )
        return [self.public_event(row) for row in rows]

    def event_summary(self, owner_id: str) -> dict[str, Any]:
        by_type: dict[str, int] = {}
        by_date: dict[str, int] = {}
        dates: set[str] = set()
        focus_minutes = 0
        projects = 0
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM learning_events WHERE owner_id = ? AND valid = 1 "
                "ORDER BY occurred_at",
                (owner_id,),
            ).fetchall()
        for row in rows:
            event = self.public_event(row)
            by_type[event["event_type"]] = by_type.get(event["event_type"], 0) + 1
            by_date[event["local_date"]] = by_date.get(event["local_date"], 0) + 1
            dates.add(event["local_date"])
            if event["event_type"] == "focus_session_completed":
                focus_minutes += int(event["metadata"].get("actual_min") or 0)
            if event["event_type"] == "project_completed":
                projects += 1
        ordered_dates = sorted(dates)
        current_streak = 0
        longest_streak = 0
        previous: date | None = None
        for key in ordered_dates:
            current = date.fromisoformat(key)
            if previous and (current - previous).days == 1:
                current_streak += 1
            else:
                current_streak = 1
            longest_streak = max(longest_streak, current_streak)
            previous = current
        today = datetime.now(LOCAL_TZ).date()
        week_start = today - timedelta(days=today.weekday())
        month_start = today.replace(day=1)
        year_start = today.replace(month=1, day=1)
        running_streak = 0
        cursor = today
        while cursor.isoformat() in dates:
            running_streak += 1
            cursor -= timedelta(days=1)
        # Yesterday's streak remains current until today ends.
        if running_streak == 0 and (today - timedelta(days=1)).isoformat() in dates:
            cursor = today - timedelta(days=1)
            while cursor.isoformat() in dates:
                running_streak += 1
                cursor -= timedelta(days=1)
        return {
            "events": len(rows),
            "by_type": by_type,
            "by_date": by_date,
            "active_days": len(dates),
            "week_active_days": sum(
                1 for key in dates if week_start.isoformat() <= key <= today.isoformat()
            ),
            "month_active_days": sum(
                1 for key in dates if month_start.isoformat() <= key <= today.isoformat()
            ),
            "year_active_days": sum(
                1 for key in dates if year_start.isoformat() <= key <= today.isoformat()
            ),
            "current_streak": running_streak,
            "longest_streak": longest_streak,
            "focus_minutes": focus_minutes,
            "projects_completed": projects,
            "last_event_at": self.public_event(rows[-1])["occurred_at"] if rows else None,
        }

    # XP -----------------------------------------------------------------
    def xp_rule(self, event_type: str) -> int:
        with self._connect() as db:
            row = db.execute(
                "SELECT xp_amount FROM xp_rules WHERE event_type = ? AND active = 1",
                (event_type,),
            ).fetchone()
        return int(row["xp_amount"]) if row else 0

    def award_xp(
        self,
        owner_id: str,
        *,
        amount: int,
        transaction_type: str,
        source_key: str,
        rule_key: str,
        event_id: str | None,
        reason: str,
    ) -> dict[str, Any] | None:
        if amount == 0:
            return None
        now = utc_now()
        row = {
            "id": _id("xp"),
            "owner_id": owner_id,
            "amount": int(amount),
            "transaction_type": transaction_type,
            "source_key": source_key,
            "rule_key": rule_key,
            "event_id": event_id,
            "reason": reason[:300],
            "created_at": now,
        }
        try:
            with self._connect() as db:
                db.execute(
                    """
                    INSERT INTO xp_transactions(
                        id, owner_id, amount, transaction_type, source_key,
                        rule_key, event_id, reason, created_at
                    ) VALUES(
                        :id, :owner_id, :amount, :transaction_type, :source_key,
                        :rule_key, :event_id, :reason, :created_at
                    )
                    """,
                    row,
                )
        except sqlite3.IntegrityError:
            return None
        return row

    def xp_balance(self, owner_id: str) -> int:
        with self._connect() as db:
            row = db.execute(
                "SELECT COALESCE(SUM(amount), 0) AS total FROM xp_transactions "
                "WHERE owner_id = ?",
                (owner_id,),
            ).fetchone()
        return int(row["total"] or 0)

    def list_xp_transactions(self, owner_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM xp_transactions WHERE owner_id = ? "
                "ORDER BY created_at DESC LIMIT ?",
                (owner_id, max(1, min(limit, 200))),
            ).fetchall()
        return [dict(row) for row in rows]

    def all_xp_transactions(self, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM xp_transactions WHERE owner_id = ? "
                "ORDER BY created_at",
                (owner_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def positive_xp_for_event(self, owner_id: str, event_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM xp_transactions WHERE owner_id = ? AND event_id = ? "
                "AND amount > 0 ORDER BY created_at",
                (owner_id, event_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def has_xp_reversal(self, owner_id: str, event_id: str) -> bool:
        with self._connect() as db:
            row = db.execute(
                "SELECT 1 FROM xp_transactions WHERE owner_id = ? AND event_id = ? "
                "AND transaction_type = 'reversal' LIMIT 1",
                (owner_id, event_id),
            ).fetchone()
        return row is not None

    # Achievements -------------------------------------------------------
    def achievement_definitions(self) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM achievement_definitions WHERE active = 1 "
                "ORDER BY sort_order"
            ).fetchall()
        return [dict(row) for row in rows]

    def user_achievements(self, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT ua.*, ad.category, ad.name, ad.description, ad.metric,
                       ad.target_value, ad.unit, ad.xp_reward, ad.icon, ad.sort_order
                FROM user_achievements ua
                JOIN achievement_definitions ad
                  ON ad.achievement_key = ua.achievement_key
                WHERE ua.owner_id = ?
                ORDER BY ua.unlocked_at DESC
                """,
                (owner_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def unlock_achievement(
        self,
        owner_id: str,
        *,
        achievement_key: str,
        reason: str,
        source_event_id: str | None,
        xp_awarded: int,
    ) -> dict[str, Any] | None:
        row = {
            "id": _id("ua"),
            "owner_id": owner_id,
            "achievement_key": achievement_key,
            "unlocked_at": utc_now(),
            "reason": reason[:300],
            "source_event_id": source_event_id,
            "xp_awarded": int(xp_awarded),
        }
        try:
            with self._connect() as db:
                db.execute(
                    """
                    INSERT INTO user_achievements(
                        id, owner_id, achievement_key, unlocked_at, reason,
                        source_event_id, xp_awarded
                    ) VALUES(
                        :id, :owner_id, :achievement_key, :unlocked_at, :reason,
                        :source_event_id, :xp_awarded
                    )
                    """,
                    row,
                )
        except sqlite3.IntegrityError:
            return None
        return row

    # Goals --------------------------------------------------------------
    def create_goal(self, owner_id: str, values: dict[str, Any]) -> dict[str, Any]:
        now = utc_now()
        row = {
            "id": _id("goal"),
            "owner_id": owner_id,
            "title": str(values["title"]).strip()[:120],
            "metric": values["metric"],
            "period_type": values["period_type"],
            "goal_kind": values.get("goal_kind") or "metric",
            "subject": str(values.get("subject") or "").strip()[:120],
            "knowledge_point": str(values.get("knowledge_point") or "").strip()[:160],
            "range_start": values["range_start"],
            "range_end": values["range_end"],
            "target_value": max(1, int(values["target_value"])),
            "min_samples": max(0, int(values.get("min_samples") or 0)),
            "capability_target": max(0.0, min(100.0, float(values.get("capability_target") or 0))),
            "status": "active",
            "completed_at": None,
            "reward_xp": 15,
            "created_at": now,
            "updated_at": now,
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO user_learning_goals(
                    id, owner_id, title, metric, goal_kind, subject,
                    knowledge_point, period_type, range_start, range_end,
                    target_value, min_samples, capability_target, status,
                    completed_at, reward_xp, created_at, updated_at
                ) VALUES(
                    :id, :owner_id, :title, :metric, :goal_kind, :subject,
                    :knowledge_point, :period_type, :range_start, :range_end,
                    :target_value, :min_samples, :capability_target, :status,
                    :completed_at, :reward_xp, :created_at, :updated_at
                )
                """,
                row,
            )
        return row

    def list_goals(self, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM user_learning_goals WHERE owner_id = ? "
                "ORDER BY CASE status WHEN 'active' THEN 0 ELSE 1 END, "
                "range_end, created_at DESC",
                (owner_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_goal(self, goal_id: str, owner_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            return _row(
                db.execute(
                    "SELECT * FROM user_learning_goals WHERE id = ? AND owner_id = ?",
                    (goal_id, owner_id),
                ).fetchone()
            )

    def update_goal(
        self,
        goal_id: str,
        owner_id: str,
        values: dict[str, Any],
    ) -> dict[str, Any] | None:
        allowed = {
            "title",
            "metric",
            "goal_kind",
            "subject",
            "knowledge_point",
            "period_type",
            "range_start",
            "range_end",
            "target_value",
            "min_samples",
            "capability_target",
            "status",
            "completed_at",
        }
        clean = {key: value for key, value in values.items() if key in allowed}
        clean["updated_at"] = utc_now()
        assignments = ", ".join(f"{key} = ?" for key in clean)
        with self._connect() as db:
            db.execute(
                f"UPDATE user_learning_goals SET {assignments} "
                "WHERE id = ? AND owner_id = ?",
                (*clean.values(), goal_id, owner_id),
            )
        return self.get_goal(goal_id, owner_id)

    def delete_goal(self, goal_id: str, owner_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM user_learning_goals WHERE id = ? AND owner_id = ?",
                (goal_id, owner_id),
            )
        return cursor.rowcount > 0

    def record_goal_history(
        self,
        owner_id: str,
        goal_id: str,
        event_type: str,
        *,
        detail: dict[str, Any] | None = None,
        snapshot: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        row = {
            "id": _id("goal-hist"),
            "owner_id": owner_id,
            "goal_id": goal_id,
            "event_type": event_type,
            "detail_json": json.dumps(detail or {}, ensure_ascii=False),
            "snapshot_json": json.dumps(snapshot or {}, ensure_ascii=False),
            "created_at": utc_now(),
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO growth_goal_history(
                    id, owner_id, goal_id, event_type, detail_json,
                    snapshot_json, created_at
                ) VALUES(
                    :id, :owner_id, :goal_id, :event_type, :detail_json,
                    :snapshot_json, :created_at
                )
                """,
                row,
            )
        return {
            **row,
            "detail": detail or {},
            "snapshot": snapshot or {},
        }

    def list_goal_history(
        self,
        owner_id: str,
        goal_id: str,
        *,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM growth_goal_history
                WHERE owner_id = ? AND goal_id = ?
                ORDER BY created_at DESC, rowid DESC LIMIT ?
                """,
                (owner_id, goal_id, max(1, min(limit, 500))),
            ).fetchall()
        return [
            {
                **dict(row),
                "detail": _json_load(row["detail_json"], {}),
                "snapshot": _json_load(row["snapshot_json"], {}),
            }
            for row in rows
        ]

    def latest_goal_history(
        self,
        owner_id: str,
        goal_id: str,
        *,
        event_type: str,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                """
                SELECT * FROM growth_goal_history
                WHERE owner_id = ? AND goal_id = ? AND event_type = ?
                ORDER BY created_at DESC, rowid DESC LIMIT 1
                """,
                (owner_id, goal_id, event_type),
            ).fetchone()
        if row is None:
            return None
        return {
            **dict(row),
            "detail": _json_load(row["detail_json"], {}),
            "snapshot": _json_load(row["snapshot_json"], {}),
        }

    # Recommendations and actions ---------------------------------------
    def upsert_recommendations(
        self,
        owner_id: str,
        recommendations: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        now = utc_now()
        with self._connect() as db:
            for item in recommendations:
                db.execute(
                    """
                    INSERT INTO growth_recommendations(
                        id, owner_id, dedupe_key, rule_type, subject,
                        knowledge_point, goal_id, title, reason,
                        evidence_summary, evidence_json, action_type,
                        action_title, target_module, target_record_id,
                        target_url, completion_condition, priority_score,
                        status, user_action_at, created_at, updated_at
                    ) VALUES(
                        :id, :owner_id, :dedupe_key, :rule_type, :subject,
                        :knowledge_point, :goal_id, :title, :reason,
                        :evidence_summary, :evidence_json, :action_type,
                        :action_title, :target_module, :target_record_id,
                        :target_url, :completion_condition, :priority_score,
                        'new', NULL, :created_at, :updated_at
                    )
                    ON CONFLICT(owner_id, dedupe_key) DO UPDATE SET
                        rule_type = excluded.rule_type,
                        subject = excluded.subject,
                        knowledge_point = excluded.knowledge_point,
                        goal_id = excluded.goal_id,
                        title = excluded.title,
                        reason = excluded.reason,
                        evidence_summary = excluded.evidence_summary,
                        evidence_json = excluded.evidence_json,
                        action_type = excluded.action_type,
                        action_title = excluded.action_title,
                        target_module = excluded.target_module,
                        target_record_id = excluded.target_record_id,
                        target_url = excluded.target_url,
                        completion_condition = excluded.completion_condition,
                        priority_score = excluded.priority_score,
                        updated_at = excluded.updated_at
                    """,
                    {
                        **item,
                        "owner_id": owner_id,
                        "evidence_json": json.dumps(
                            item.get("evidence") or {},
                            ensure_ascii=False,
                        ),
                        "created_at": now,
                        "updated_at": now,
                    },
                )
        keys = [item["dedupe_key"] for item in recommendations]
        if not keys:
            return []
        placeholders = ",".join("?" for _ in keys)
        with self._connect() as db:
            rows = db.execute(
                f"""
                SELECT * FROM growth_recommendations
                WHERE owner_id = ? AND dedupe_key IN ({placeholders})
                """,
                (owner_id, *keys),
            ).fetchall()
        return [self.public_recommendation(row) for row in rows]

    def list_recommendations(
        self,
        owner_id: str,
        *,
        statuses: set[str] | None = None,
        dedupe_keys: set[str] | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        where = ["owner_id = ?"]
        params: list[Any] = [owner_id]
        if dedupe_keys is not None:
            if not dedupe_keys:
                return {
                    "items": [],
                    "total": 0,
                    "limit": max(1, min(limit, 100)),
                    "offset": max(0, offset),
                }
            placeholders = ",".join("?" for _ in dedupe_keys)
            where.append(f"dedupe_key IN ({placeholders})")
            params.extend(sorted(dedupe_keys))
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            where.append(f"status IN ({placeholders})")
            params.extend(sorted(statuses))
        clause = " AND ".join(where)
        with self._connect() as db:
            total = db.execute(
                f"SELECT COUNT(*) AS count FROM growth_recommendations WHERE {clause}",
                tuple(params),
            ).fetchone()["count"]
            rows = db.execute(
                f"""
                SELECT * FROM growth_recommendations WHERE {clause}
                ORDER BY
                    CASE status
                        WHEN 'new' THEN 0
                        WHEN 'viewed' THEN 1
                        WHEN 'accepted' THEN 2
                        WHEN 'deferred' THEN 3
                        WHEN 'completed' THEN 4
                        ELSE 5
                    END,
                    priority_score DESC, updated_at DESC, created_at DESC, id
                LIMIT ? OFFSET ?
                """,
                (*params, max(1, min(limit, 100)), max(0, offset)),
            ).fetchall()
        return {
            "items": [self.public_recommendation(row) for row in rows],
            "total": int(total),
            "limit": max(1, min(limit, 100)),
            "offset": max(0, offset),
        }

    def get_recommendation(
        self,
        owner_id: str,
        recommendation_id: str,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                """
                SELECT * FROM growth_recommendations
                WHERE owner_id = ? AND id = ?
                """,
                (owner_id, recommendation_id),
            ).fetchone()
        return self.public_recommendation(row) if row else None

    def update_recommendation_state(
        self,
        owner_id: str,
        recommendation_id: str,
        status: str,
    ) -> dict[str, Any] | None:
        now = utc_now()
        with self._connect() as db:
            db.execute(
                """
                UPDATE growth_recommendations
                SET status = ?, user_action_at = ?, updated_at = ?
                WHERE owner_id = ? AND id = ?
                """,
                (status, now, now, owner_id, recommendation_id),
            )
        return self.get_recommendation(owner_id, recommendation_id)

    def create_learning_action(
        self,
        owner_id: str,
        recommendation: dict[str, Any],
        *,
        baseline_evidence: list[str],
    ) -> dict[str, Any]:
        now = utc_now()
        row = {
            "id": _id("growth-action"),
            "owner_id": owner_id,
            "recommendation_id": recommendation["id"],
            "goal_id": recommendation.get("goal_id") or "",
            "subject": recommendation.get("subject") or "",
            "knowledge_point": recommendation.get("knowledge_point") or "",
            "action_type": recommendation["action_type"],
            "title": recommendation["action_title"],
            "target_module": recommendation["target_module"],
            "target_record_id": recommendation.get("target_record_id") or "",
            "target_url": recommendation["target_url"],
            "completion_condition": recommendation["completion_condition"],
            "baseline_evidence_json": json.dumps(
                baseline_evidence,
                ensure_ascii=False,
            ),
            "status": "in_progress",
            "completion_source": "",
            "completion_evidence_json": "{}",
            "started_at": now,
            "completed_at": None,
            "created_at": now,
            "updated_at": now,
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT OR IGNORE INTO growth_learning_actions(
                    id, owner_id, recommendation_id, goal_id, subject,
                    knowledge_point, action_type, title, target_module,
                    target_record_id, target_url, completion_condition,
                    baseline_evidence_json, status, completion_source,
                    completion_evidence_json, started_at, completed_at,
                    created_at, updated_at
                ) VALUES(
                    :id, :owner_id, :recommendation_id, :goal_id, :subject,
                    :knowledge_point, :action_type, :title, :target_module,
                    :target_record_id, :target_url, :completion_condition,
                    :baseline_evidence_json, :status, :completion_source,
                    :completion_evidence_json, :started_at, :completed_at,
                    :created_at, :updated_at
                )
                """,
                row,
            )
        item = self.get_action_by_recommendation(
            owner_id,
            recommendation["id"],
        )
        return item or self.public_learning_action(row)

    def get_action_by_recommendation(
        self,
        owner_id: str,
        recommendation_id: str,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                """
                SELECT * FROM growth_learning_actions
                WHERE owner_id = ? AND recommendation_id = ?
                """,
                (owner_id, recommendation_id),
            ).fetchone()
        return self.public_learning_action(row) if row else None

    def get_learning_action(
        self,
        owner_id: str,
        action_id: str,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                """
                SELECT * FROM growth_learning_actions
                WHERE owner_id = ? AND id = ?
                """,
                (owner_id, action_id),
            ).fetchone()
        return self.public_learning_action(row) if row else None

    def list_learning_actions(
        self,
        owner_id: str,
        *,
        statuses: set[str] | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        where = ["owner_id = ?"]
        params: list[Any] = [owner_id]
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            where.append(f"status IN ({placeholders})")
            params.extend(sorted(statuses))
        with self._connect() as db:
            rows = db.execute(
                f"""
                SELECT * FROM growth_learning_actions
                WHERE {' AND '.join(where)}
                ORDER BY updated_at DESC LIMIT ?
                """,
                (*params, max(1, min(limit, 500))),
            ).fetchall()
        return [self.public_learning_action(row) for row in rows]

    def update_learning_action(
        self,
        owner_id: str,
        action_id: str,
        *,
        status: str,
        completion_source: str,
        completion_evidence: dict[str, Any],
    ) -> dict[str, Any] | None:
        now = utc_now()
        completed_at = now if status in {"completed", "self_reported"} else None
        with self._connect() as db:
            db.execute(
                """
                UPDATE growth_learning_actions
                SET status = ?, completion_source = ?,
                    completion_evidence_json = ?, completed_at = ?,
                    updated_at = ?
                WHERE owner_id = ? AND id = ?
                """,
                (
                    status,
                    completion_source,
                    json.dumps(completion_evidence, ensure_ascii=False),
                    completed_at,
                    now,
                    owner_id,
                    action_id,
                ),
            )
        return self.get_learning_action(owner_id, action_id)

    @staticmethod
    def public_recommendation(
        row: sqlite3.Row | dict[str, Any],
    ) -> dict[str, Any]:
        item = dict(row)
        item["evidence"] = _json_load(item.pop("evidence_json", "{}"), {})
        return item

    @staticmethod
    def public_learning_action(
        row: sqlite3.Row | dict[str, Any],
    ) -> dict[str, Any]:
        item = dict(row)
        item["baseline_evidence"] = _json_load(
            item.pop("baseline_evidence_json", "[]"),
            [],
        )
        item["completion_evidence"] = _json_load(
            item.pop("completion_evidence_json", "{}"),
            {},
        )
        return item

    # Portfolio ----------------------------------------------------------
    def add_portfolio(self, owner_id: str, values: dict[str, Any]) -> dict[str, Any]:
        now = utc_now()
        row = {
            "id": _id("work"),
            "owner_id": owner_id,
            "source_module": values["source_module"],
            "source_record_id": values["source_record_id"],
            "source_type": values["source_type"],
            "source_title": values["source_title"],
            "display_title": values.get("display_title") or values["source_title"],
            "description": str(values.get("description") or "")[:800],
            "related_task_id": str(values.get("related_task_id") or "")[:120],
            "is_private": 1 if values.get("is_private", True) else 0,
            "is_favorite": 1 if values.get("is_favorite") else 0,
            "is_pinned": 1 if values.get("is_pinned") else 0,
            "sort_order": int(values.get("sort_order") or 0),
            "business_created_at": values.get("business_created_at") or utc_now(),
            "created_at": now,
            "updated_at": now,
        }
        try:
            with self._connect() as db:
                db.execute(
                    """
                    INSERT INTO portfolio_items(
                        id, owner_id, source_module, source_record_id, source_type,
                        source_title, display_title, description, related_task_id,
                        is_private, is_favorite, is_pinned, sort_order,
                        business_created_at, created_at, updated_at
                    ) VALUES(
                        :id, :owner_id, :source_module, :source_record_id, :source_type,
                        :source_title, :display_title, :description, :related_task_id,
                        :is_private, :is_favorite, :is_pinned, :sort_order,
                        :business_created_at, :created_at, :updated_at
                    )
                    """,
                    row,
                )
        except sqlite3.IntegrityError as exc:
            raise ValueError("该成果已经在作品集中") from exc
        return row

    def list_portfolio(
        self,
        owner_id: str,
        *,
        query: str = "",
        source_type: str = "",
        start: str | None = None,
        end: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        where = ["owner_id = ?"]
        params: list[Any] = [owner_id]
        if query.strip():
            where.append(
                "(display_title LIKE ? OR description LIKE ? OR source_title LIKE ?)"
            )
            needle = f"%{query.strip()}%"
            params.extend([needle, needle, needle])
        if source_type:
            where.append("source_type = ?")
            params.append(source_type)
        if start:
            where.append("date(business_created_at, '+8 hours') >= ?")
            params.append(start)
        if end:
            where.append("date(business_created_at, '+8 hours') <= ?")
            params.append(end)
        clause = " AND ".join(where)
        with self._connect() as db:
            total = db.execute(
                f"SELECT COUNT(*) AS count FROM portfolio_items WHERE {clause}",
                params,
            ).fetchone()["count"]
            rows = db.execute(
                f"SELECT * FROM portfolio_items WHERE {clause} "
                "ORDER BY is_pinned DESC, sort_order, updated_at DESC "
                "LIMIT ? OFFSET ?",
                (*params, max(1, min(limit, 200)), max(0, offset)),
            ).fetchall()
        return {
            "items": [dict(row) for row in rows],
            "total": int(total),
            "limit": max(1, min(limit, 200)),
            "offset": max(0, offset),
        }

    def all_portfolio_ids(self, owner_id: str) -> list[str]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT id FROM portfolio_items WHERE owner_id = ?",
                (owner_id,),
            ).fetchall()
        return [row["id"] for row in rows]

    def reorder_portfolio(
        self,
        owner_id: str,
        item_ids: list[str],
    ) -> None:
        now = utc_now()
        with self._connect() as db:
            for index, item_id in enumerate(item_ids):
                db.execute(
                    "UPDATE portfolio_items SET sort_order = ?, updated_at = ? "
                    "WHERE id = ? AND owner_id = ?",
                    (index, now, item_id, owner_id),
                )

    def get_portfolio(self, item_id: str, owner_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            return _row(
                db.execute(
                    "SELECT * FROM portfolio_items WHERE id = ? AND owner_id = ?",
                    (item_id, owner_id),
                ).fetchone()
            )

    def update_portfolio(
        self,
        item_id: str,
        owner_id: str,
        values: dict[str, Any],
    ) -> dict[str, Any] | None:
        allowed = {
            "display_title",
            "description",
            "related_task_id",
            "is_private",
            "is_favorite",
            "is_pinned",
            "sort_order",
        }
        clean = {key: value for key, value in values.items() if key in allowed}
        for key in ("is_private", "is_favorite", "is_pinned"):
            if key in clean:
                clean[key] = 1 if clean[key] else 0
        clean["updated_at"] = utc_now()
        assignments = ", ".join(f"{key} = ?" for key in clean)
        with self._connect() as db:
            db.execute(
                f"UPDATE portfolio_items SET {assignments} "
                "WHERE id = ? AND owner_id = ?",
                (*clean.values(), item_id, owner_id),
            )
        return self.get_portfolio(item_id, owner_id)

    def delete_portfolio(self, item_id: str, owner_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM portfolio_items WHERE id = ? AND owner_id = ?",
                (item_id, owner_id),
            )
        return cursor.rowcount > 0

    # Reports ------------------------------------------------------------
    def create_report(
        self,
        owner_id: str,
        *,
        title: str,
        report_type: str,
        range_start: str,
        range_end: str,
        markdown: str,
        stats: dict[str, Any],
        sources: list[dict[str, Any]],
    ) -> dict[str, Any]:
        now = utc_now()
        row = {
            "id": _id("report"),
            "owner_id": owner_id,
            "title": title[:160],
            "report_type": report_type,
            "range_start": range_start,
            "range_end": range_end,
            "markdown": markdown,
            "stats_json": json.dumps(stats, ensure_ascii=False),
            "user_reflection": "",
            "generated_at": now,
            "updated_at": now,
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO learning_reports(
                    id, owner_id, title, report_type, range_start, range_end,
                    markdown, stats_json, user_reflection, generated_at, updated_at
                ) VALUES(
                    :id, :owner_id, :title, :report_type, :range_start, :range_end,
                    :markdown, :stats_json, :user_reflection, :generated_at, :updated_at
                )
                """,
                row,
            )
            for source in sources[:500]:
                db.execute(
                    """
                    INSERT INTO report_sources(
                        id, report_id, owner_id, source_module, source_type,
                        source_record_id, title, occurred_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        _id("rpt-src"),
                        row["id"],
                        owner_id,
                        source["source_module"],
                        source["source_type"],
                        source["source_record_id"],
                        source["title"],
                        source["occurred_at"],
                    ),
                )
        return self.get_report(row["id"], owner_id) or {}

    def get_report(self, report_id: str, owner_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM learning_reports WHERE id = ? AND owner_id = ?",
                (report_id, owner_id),
            ).fetchone()
            if row is None:
                return None
            sources = db.execute(
                "SELECT * FROM report_sources WHERE report_id = ? AND owner_id = ? "
                "ORDER BY occurred_at",
                (report_id, owner_id),
            ).fetchall()
        item = dict(row)
        item["stats"] = _json_load(item.pop("stats_json", "{}"), {})
        item["sources"] = [dict(source) for source in sources]
        return item

    def list_reports(self, owner_id: str) -> list[dict[str, Any]]:
        page = self.list_reports_page(owner_id, limit=2000, offset=0)
        return page["items"]

    def list_reports_page(
        self,
        owner_id: str,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        with self._connect() as db:
            total = db.execute(
                "SELECT COUNT(*) AS count FROM learning_reports WHERE owner_id = ?",
                (owner_id,),
            ).fetchone()["count"]
            rows = db.execute(
                "SELECT id FROM learning_reports WHERE owner_id = ? "
                "ORDER BY generated_at DESC LIMIT ? OFFSET ?",
                (owner_id, max(1, min(limit, 100)), max(0, offset)),
            ).fetchall()
            report_ids = [row["id"] for row in rows]
            if not report_ids:
                return {
                    "items": [],
                    "total": int(total),
                    "limit": max(1, min(limit, 100)),
                    "offset": max(0, offset),
                }
            placeholders = ",".join("?" for _ in report_ids)
            report_rows = db.execute(
                f"SELECT * FROM learning_reports WHERE owner_id = ? "
                f"AND id IN ({placeholders}) ORDER BY generated_at DESC",
                (owner_id, *report_ids),
            ).fetchall()
            source_rows = db.execute(
                f"SELECT * FROM report_sources WHERE owner_id = ? "
                f"AND report_id IN ({placeholders}) ORDER BY occurred_at",
                (owner_id, *report_ids),
            ).fetchall()
        sources_by_report: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for source in source_rows:
            sources_by_report[source["report_id"]].append(dict(source))
        by_id = {
            row["id"]: {
                **dict(row),
                "stats": _json_load(row["stats_json"], {}),
                "sources": sources_by_report.get(row["id"], []),
            }
            for row in report_rows
        }
        for item in by_id.values():
            item.pop("stats_json", None)
        return {
            "items": [by_id[item_id] for item_id in report_ids if item_id in by_id],
            "total": int(total),
            "limit": max(1, min(limit, 100)),
            "offset": max(0, offset),
        }

    def create_self_assessment(
        self,
        owner_id: str,
        *,
        subject: str,
        knowledge_point: str,
        assessment: str,
        note: str,
    ) -> dict[str, Any]:
        row = {
            "id": _id("self"),
            "owner_id": owner_id,
            "subject": subject[:120],
            "knowledge_point": knowledge_point[:160],
            "assessment": assessment,
            "note": note[:1000],
            "created_at": utc_now(),
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO knowledge_self_assessments(
                    id, owner_id, subject, knowledge_point, assessment,
                    note, created_at
                ) VALUES(
                    :id, :owner_id, :subject, :knowledge_point, :assessment,
                    :note, :created_at
                )
                """,
                row,
            )
        return row

    def list_self_assessments(
        self,
        owner_id: str,
        *,
        subject: str = "",
        knowledge_point: str = "",
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        where = ["owner_id = ?"]
        params: list[Any] = [owner_id]
        if subject:
            where.append("subject = ?")
            params.append(subject)
        if knowledge_point:
            where.append("knowledge_point = ?")
            params.append(knowledge_point)
        with self._connect() as db:
            rows = db.execute(
                f"SELECT * FROM knowledge_self_assessments "
                f"WHERE {' AND '.join(where)} ORDER BY created_at DESC LIMIT ?",
                (*params, max(1, min(limit, 200))),
            ).fetchall()
        return [dict(row) for row in rows]

    def update_report(
        self,
        report_id: str,
        owner_id: str,
        values: dict[str, Any],
    ) -> dict[str, Any] | None:
        allowed = {"title", "markdown", "user_reflection"}
        clean = {key: value for key, value in values.items() if key in allowed}
        clean["updated_at"] = utc_now()
        assignments = ", ".join(f"{key} = ?" for key in clean)
        with self._connect() as db:
            db.execute(
                f"UPDATE learning_reports SET {assignments} "
                "WHERE id = ? AND owner_id = ?",
                (*clean.values(), report_id, owner_id),
            )
        return self.get_report(report_id, owner_id)

    def delete_report(self, report_id: str, owner_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM learning_reports WHERE id = ? AND owner_id = ?",
                (report_id, owner_id),
            )
        return cursor.rowcount > 0

    @staticmethod
    def public_event(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        item = dict(row)
        item["metadata"] = _json_load(item.pop("metadata_json", "{}"), {})
        item["valid"] = bool(item.get("valid"))
        item["source_deleted"] = bool(item.get("source_deleted"))
        return item
