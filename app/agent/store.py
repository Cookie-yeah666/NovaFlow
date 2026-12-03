from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:20]}"


class AgentStore:
    """Persistence for Agent tasks, events, tools, approvals and changes."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def _init_schema(self) -> None:
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS agent_workspaces (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    root_path TEXT NOT NULL,
                    permission TEXT NOT NULL DEFAULT 'approval',
                    status TEXT NOT NULL DEFAULT 'ready',
                    favorite INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    archived_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_agent_workspaces_owner
                    ON agent_workspaces(owner_id, updated_at);

                CREATE TABLE IF NOT EXISTS agent_tasks (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    conversation_id TEXT NOT NULL,
                    workspace_id TEXT,
                    title TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    status TEXT NOT NULL,
                    plan_json TEXT NOT NULL DEFAULT '[]',
                    state_json TEXT NOT NULL DEFAULT '{}',
                    error TEXT NOT NULL DEFAULT '',
                    worker_id TEXT NOT NULL DEFAULT '',
                    lease_expires_at TEXT,
                    heartbeat_at TEXT,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    cancel_requested INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    finished_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_agent_tasks_owner
                    ON agent_tasks(owner_id, updated_at);
                CREATE INDEX IF NOT EXISTS idx_agent_tasks_conversation
                    ON agent_tasks(conversation_id, owner_id);

                CREATE TABLE IF NOT EXISTS agent_events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    task_id TEXT NOT NULL,
                    conversation_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_agent_events_task
                    ON agent_events(task_id, seq);

                CREATE TABLE IF NOT EXISTS agent_tool_calls (
                    id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    arguments_json TEXT NOT NULL,
                    result_json TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    finished_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_agent_tool_calls_task
                    ON agent_tool_calls(task_id, started_at);

                CREATE TABLE IF NOT EXISTS agent_approvals (
                    id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    tool_call_id TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    decided_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_agent_approvals_task
                    ON agent_approvals(task_id, created_at);

                CREATE TABLE IF NOT EXISTS agent_file_changes (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    task_id TEXT,
                    tool_call_id TEXT,
                    source TEXT NOT NULL DEFAULT 'file_tool',
                    change_type TEXT NOT NULL DEFAULT 'modified',
                    path TEXT NOT NULL,
                    before_path TEXT NOT NULL DEFAULT '',
                    before_text TEXT NOT NULL DEFAULT '',
                    after_text TEXT NOT NULL DEFAULT '',
                    before_artifact TEXT NOT NULL DEFAULT '',
                    after_artifact TEXT NOT NULL DEFAULT '',
                    before_hash TEXT NOT NULL DEFAULT '',
                    after_hash TEXT NOT NULL DEFAULT '',
                    diff TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'applied',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_agent_file_changes_workspace
                    ON agent_file_changes(owner_id, workspace_id, created_at);

                CREATE TABLE IF NOT EXISTS agent_terminal_history (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    task_id TEXT,
                    command TEXT NOT NULL,
                    cwd TEXT NOT NULL,
                    stdout TEXT NOT NULL,
                    stderr TEXT NOT NULL,
                    exit_code INTEGER,
                    duration_ms INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_agent_terminal_workspace
                    ON agent_terminal_history(owner_id, workspace_id, created_at);

                CREATE TABLE IF NOT EXISTS agent_mcp_servers (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    transport TEXT NOT NULL,
                    url TEXT NOT NULL,
                    headers_json TEXT NOT NULL DEFAULT '{}',
                    tools_json TEXT NOT NULL DEFAULT '[]',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS agent_skills (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS agent_workers (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    last_heartbeat TEXT NOT NULL
                );
                """
            )
            workspace_columns = [
                row[1]
                for row in db.execute("PRAGMA table_info(agent_workspaces)").fetchall()
            ]
            if "favorite" not in workspace_columns:
                db.execute(
                    "ALTER TABLE agent_workspaces ADD COLUMN favorite INTEGER NOT NULL DEFAULT 0"
                )
            task_columns = [
                row[1]
                for row in db.execute("PRAGMA table_info(agent_tasks)").fetchall()
            ]
            for column, definition in {
                "worker_id": "TEXT NOT NULL DEFAULT ''",
                "lease_expires_at": "TEXT",
                "heartbeat_at": "TEXT",
                "attempts": "INTEGER NOT NULL DEFAULT 0",
                "cancel_requested": "INTEGER NOT NULL DEFAULT 0",
            }.items():
                if column not in task_columns:
                    db.execute(
                        f"ALTER TABLE agent_tasks ADD COLUMN {column} {definition}"
                    )
            change_columns = [
                row[1]
                for row in db.execute("PRAGMA table_info(agent_file_changes)").fetchall()
            ]
            for column, definition in {
                "tool_call_id": "TEXT",
                "source": "TEXT NOT NULL DEFAULT 'file_tool'",
                "change_type": "TEXT NOT NULL DEFAULT 'modified'",
                "before_path": "TEXT NOT NULL DEFAULT ''",
                "before_artifact": "TEXT NOT NULL DEFAULT ''",
                "after_artifact": "TEXT NOT NULL DEFAULT ''",
                "before_hash": "TEXT NOT NULL DEFAULT ''",
                "after_hash": "TEXT NOT NULL DEFAULT ''",
            }.items():
                if column not in change_columns:
                    db.execute(
                        f"ALTER TABLE agent_file_changes ADD COLUMN {column} {definition}"
                    )

    # ------------------------------------------------------------------
    # Workspaces
    # ------------------------------------------------------------------
    def create_workspace(
        self,
        owner_id: str,
        *,
        workspace_id: str | None = None,
        name: str,
        root_path: str,
        permission: str = "approval",
    ) -> dict[str, Any]:
        now = _now()
        row = {
            "id": workspace_id or _id("ws"),
            "owner_id": owner_id,
            "name": name.strip()[:80] or "未命名工作区",
            "root_path": root_path,
            "permission": permission if permission in {"project", "approval", "full"} else "approval",
            "status": "ready",
            "favorite": 0,
            "created_at": now,
            "updated_at": now,
            "archived_at": None,
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO agent_workspaces(
                    id, owner_id, name, root_path, permission, status, favorite,
                    created_at, updated_at, archived_at
                ) VALUES(
                    :id, :owner_id, :name, :root_path, :permission, :status, :favorite,
                    :created_at, :updated_at, :archived_at
                )
                """,
                row,
            )
        return row

    def list_workspaces(self, owner_id: str, *, include_archived: bool = False) -> list[dict[str, Any]]:
        query = "SELECT * FROM agent_workspaces WHERE owner_id = ?"
        params: list[Any] = [owner_id]
        if not include_archived:
            query += " AND archived_at IS NULL"
        query += " ORDER BY favorite DESC, updated_at DESC"
        with self._connect() as db:
            return [dict(row) for row in db.execute(query, params).fetchall()]

    def get_workspace(self, workspace_id: str, owner_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM agent_workspaces WHERE id = ? AND owner_id = ?",
                (workspace_id, owner_id),
            ).fetchone()
        return dict(row) if row else None

    def update_workspace(
        self,
        workspace_id: str,
        owner_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any] | None:
        allowed = {"name", "permission", "status", "archived_at", "favorite"}
        fields = {key: value for key, value in updates.items() if key in allowed}
        if fields:
            fields["updated_at"] = _now()
            assignments = ", ".join(f"{key} = ?" for key in fields)
            values = [*fields.values(), workspace_id, owner_id]
            with self._connect() as db:
                db.execute(
                    f"UPDATE agent_workspaces SET {assignments} WHERE id = ? AND owner_id = ?",
                    values,
                )
        return self.get_workspace(workspace_id, owner_id)

    def delete_workspace(self, workspace_id: str, owner_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM agent_workspaces WHERE id = ? AND owner_id = ?",
                (workspace_id, owner_id),
            )
        return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # Tasks and events
    # ------------------------------------------------------------------
    def create_task(
        self,
        owner_id: str,
        *,
        conversation_id: str,
        workspace_id: str | None,
        title: str,
        prompt: str,
        plan: list[dict[str, Any]],
    ) -> dict[str, Any]:
        now = _now()
        row = {
            "id": _id("task"),
            "owner_id": owner_id,
            "conversation_id": conversation_id,
            "workspace_id": workspace_id,
            "title": title.strip()[:100] or "Agent 任务",
            "prompt": prompt,
            "status": "queued",
            "plan_json": json.dumps(plan, ensure_ascii=False),
            "state_json": "{}",
            "error": "",
            "worker_id": "",
            "lease_expires_at": None,
            "heartbeat_at": None,
            "attempts": 0,
            "cancel_requested": 0,
            "created_at": now,
            "updated_at": now,
            "finished_at": None,
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO agent_tasks(
                    id, owner_id, conversation_id, workspace_id, title, prompt,
                    status, plan_json, state_json, error, worker_id,
                    lease_expires_at, heartbeat_at, attempts, cancel_requested, created_at,
                    updated_at, finished_at
                ) VALUES(
                    :id, :owner_id, :conversation_id, :workspace_id, :title,
                    :prompt, :status, :plan_json, :state_json, :error, :worker_id,
                    :lease_expires_at, :heartbeat_at, :attempts, :cancel_requested,
                    :created_at, :updated_at, :finished_at
                )
                """,
                row,
            )
        return self.get_task(row["id"], owner_id) or row

    @staticmethod
    def _task_public(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        item = dict(row)
        for key in ("plan_json", "state_json"):
            value = item.pop(key, "[]" if key == "plan_json" else "{}")
            public_key = "plan" if key == "plan_json" else "state"
            try:
                item[public_key] = json.loads(value or ("[]" if key == "plan_json" else "{}"))
            except (TypeError, json.JSONDecodeError):
                item[public_key] = [] if key == "plan_json" else {}
        if item.get("workspace_id") is None:
            item["workspace_id"] = ""
        item["cancel_requested"] = bool(item.get("cancel_requested"))
        return item

    def get_task(self, task_id: str, owner_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM agent_tasks WHERE id = ? AND owner_id = ?",
                (task_id, owner_id),
            ).fetchone()
        return self._task_public(row) if row else None

    def list_tasks(
        self,
        owner_id: str,
        *,
        conversation_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM agent_tasks WHERE owner_id = ?"
        params: list[Any] = [owner_id]
        if conversation_id:
            query += " AND conversation_id = ?"
            params.append(conversation_id)
        query += " ORDER BY updated_at DESC LIMIT ?"
        params.append(max(1, min(limit, 300)))
        with self._connect() as db:
            rows = db.execute(query, params).fetchall()
        return [self._task_public(row) for row in rows]

    def update_task(self, task_id: str, owner_id: str, **updates: Any) -> dict[str, Any] | None:
        allowed = {
            "status",
            "plan",
            "state",
            "error",
            "finished_at",
            "workspace_id",
            "title",
            "worker_id",
            "lease_expires_at",
            "heartbeat_at",
            "attempts",
            "cancel_requested",
        }
        fields: dict[str, Any] = {}
        for key, value in updates.items():
            if key not in allowed:
                continue
            if key == "plan":
                fields["plan_json"] = json.dumps(value or [], ensure_ascii=False)
            elif key == "state":
                fields["state_json"] = json.dumps(value or {}, ensure_ascii=False)
            else:
                fields[key] = value
        if fields:
            fields["updated_at"] = _now()
            assignments = ", ".join(f"{key} = ?" for key in fields)
            with self._connect() as db:
                db.execute(
                    f"UPDATE agent_tasks SET {assignments} WHERE id = ? AND owner_id = ?",
                    [*fields.values(), task_id, owner_id],
                )
        return self.get_task(task_id, owner_id)

    def recover_interrupted(self, *, include_queued: bool = False) -> int:
        statuses = "('running', 'queued')" if include_queued else "('running')"
        with self._connect() as db:
            cursor = db.execute(
                f"""
                UPDATE agent_tasks
                SET status = 'interrupted', updated_at = ?,
                    error = CASE WHEN error = '' THEN '服务重启，任务已暂停' ELSE error END
                WHERE status IN {statuses}
                """,
                (_now(),),
            )
        return cursor.rowcount

    def claim_next_task(
        self,
        worker_id: str,
        *,
        lease_seconds: int = 30,
    ) -> dict[str, Any] | None:
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat(timespec="seconds")
        lease = (now_dt + timedelta(seconds=lease_seconds)).isoformat(
            timespec="seconds"
        )
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """
                SELECT id, owner_id FROM agent_tasks
                WHERE status = 'queued'
                  AND cancel_requested = 0
                  AND (lease_expires_at IS NULL OR lease_expires_at < ?)
                ORDER BY updated_at ASC
                LIMIT 1
                """,
                (now,),
            ).fetchone()
            if row is None:
                db.commit()
                return None
            db.execute(
                """
                UPDATE agent_tasks
                SET status = 'running', worker_id = ?, lease_expires_at = ?,
                    heartbeat_at = ?, attempts = attempts + 1, updated_at = ?
                WHERE id = ? AND status = 'queued'
                """,
                (worker_id, lease, now, now, row["id"]),
            )
            db.commit()
        return self.get_task(row["id"], row["owner_id"])

    def heartbeat_task(
        self,
        task_id: str,
        owner_id: str,
        worker_id: str,
        *,
        lease_seconds: int = 30,
    ) -> dict[str, Any] | None:
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat(timespec="seconds")
        lease = (now_dt + timedelta(seconds=lease_seconds)).isoformat(
            timespec="seconds"
        )
        with self._connect() as db:
            cursor = db.execute(
                """
                UPDATE agent_tasks
                SET heartbeat_at = ?, lease_expires_at = ?
                WHERE id = ? AND owner_id = ? AND worker_id = ?
                  AND status IN ('running', 'waiting_approval')
                """,
                (now, lease, task_id, owner_id, worker_id),
            )
        return self.get_task(task_id, owner_id) if cursor.rowcount else None

    def recover_expired_leases(self, *, now: str | None = None) -> int:
        timestamp = now or datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as db:
            cursor = db.execute(
                """
                UPDATE agent_tasks
                SET status = 'queued', worker_id = '', lease_expires_at = NULL,
                    heartbeat_at = NULL, updated_at = ?,
                    error = CASE WHEN error = '' THEN 'Worker 租约过期，任务已重新排队' ELSE error END
                WHERE status = 'running'
                  AND lease_expires_at IS NOT NULL
                  AND lease_expires_at < ?
                  AND cancel_requested = 0
                """,
                (timestamp, timestamp),
            )
        return cursor.rowcount

    def release_task(
        self,
        task_id: str,
        owner_id: str,
        worker_id: str,
    ) -> None:
        with self._connect() as db:
            db.execute(
                """
                UPDATE agent_tasks
                SET worker_id = '', lease_expires_at = NULL, heartbeat_at = NULL
                WHERE id = ? AND owner_id = ? AND worker_id = ?
                """,
                (task_id, owner_id, worker_id),
            )

    def register_worker(self, worker_id: str) -> None:
        now = _now()
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO agent_workers(id, status, started_at, last_heartbeat)
                VALUES (?, 'running', ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    status = 'running',
                    started_at = excluded.started_at,
                    last_heartbeat = excluded.last_heartbeat
                """,
                (worker_id, now, now),
            )

    def worker_heartbeat(self, worker_id: str) -> None:
        with self._connect() as db:
            db.execute(
                "UPDATE agent_workers SET status = 'running', last_heartbeat = ? WHERE id = ?",
                (_now(), worker_id),
            )

    def unregister_worker(self, worker_id: str) -> None:
        with self._connect() as db:
            db.execute(
                "UPDATE agent_workers SET status = 'stopped', last_heartbeat = ? WHERE id = ?",
                (_now(), worker_id),
            )

    def list_workers(self) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM agent_workers ORDER BY last_heartbeat DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def queue_stats(self) -> dict[str, int]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT status, COUNT(*) AS count FROM agent_tasks GROUP BY status"
            ).fetchall()
        return {row["status"]: int(row["count"]) for row in rows}

    def add_event(
        self,
        task_id: str,
        owner_id: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        task = self.get_task(task_id, owner_id)
        if task is None:
            raise LookupError("任务不存在")
        now = _now()
        event_id = _id("evt")
        with self._connect() as db:
            cursor = db.execute(
                """
                INSERT INTO agent_events(
                    event_id, task_id, conversation_id, owner_id,
                    event_type, payload_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    task_id,
                    task["conversation_id"],
                    owner_id,
                    event_type,
                    json.dumps(payload, ensure_ascii=False),
                    now,
                ),
            )
            seq = int(cursor.lastrowid)
        return {
            "eventId": event_id,
            "seq": seq,
            "taskId": task_id,
            "sessionId": task["conversation_id"],
            "timestamp": now,
            "eventType": event_type,
            "payload": payload,
        }

    def list_events(
        self,
        task_id: str,
        owner_id: str,
        *,
        after: int = 0,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM agent_events
                WHERE task_id = ? AND owner_id = ? AND seq > ?
                ORDER BY seq ASC LIMIT ?
                """,
                (task_id, owner_id, max(0, after), max(1, min(limit, 1000))),
            ).fetchall()
        events = []
        for row in rows:
            try:
                payload = json.loads(row["payload_json"])
            except json.JSONDecodeError:
                payload = {}
            events.append(
                {
                    "eventId": row["event_id"],
                    "seq": row["seq"],
                    "taskId": row["task_id"],
                    "sessionId": row["conversation_id"],
                    "timestamp": row["created_at"],
                    "eventType": row["event_type"],
                    "payload": payload,
                }
            )
        return events

    # ------------------------------------------------------------------
    # Tool calls and approvals
    # ------------------------------------------------------------------
    def create_tool_call(
        self,
        task_id: str,
        owner_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        status: str = "running",
    ) -> dict[str, Any]:
        row = {
            "id": _id("tool"),
            "task_id": task_id,
            "owner_id": owner_id,
            "tool_name": tool_name,
            "arguments_json": json.dumps(arguments, ensure_ascii=False),
            "result_json": "{}",
            "status": status,
            "started_at": _now(),
            "finished_at": None,
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO agent_tool_calls(
                    id, task_id, owner_id, tool_name, arguments_json,
                    result_json, status, started_at, finished_at
                ) VALUES(
                    :id, :task_id, :owner_id, :tool_name, :arguments_json,
                    :result_json, :status, :started_at, :finished_at
                )
                """,
                row,
            )
        return self.get_tool_call(row["id"], owner_id) or row

    @staticmethod
    def _tool_public(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["arguments"] = json.loads(item.pop("arguments_json") or "{}")
        item["result"] = json.loads(item.pop("result_json") or "{}")
        return item

    def get_tool_call(self, call_id: str, owner_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM agent_tool_calls WHERE id = ? AND owner_id = ?",
                (call_id, owner_id),
            ).fetchone()
        return self._tool_public(row) if row else None

    def finish_tool_call(
        self,
        call_id: str,
        owner_id: str,
        *,
        status: str,
        result: dict[str, Any],
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            db.execute(
                """
                UPDATE agent_tool_calls
                SET result_json = ?, status = ?, finished_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (
                    json.dumps(result, ensure_ascii=False),
                    status,
                    _now(),
                    call_id,
                    owner_id,
                ),
            )
            row = db.execute(
                "SELECT * FROM agent_tool_calls WHERE id = ? AND owner_id = ?",
                (call_id, owner_id),
            ).fetchone()
        return self._tool_public(row) if row else None

    def create_approval(
        self,
        task_id: str,
        owner_id: str,
        *,
        tool_call_id: str,
        summary: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        row = {
            "id": _id("approval"),
            "task_id": task_id,
            "owner_id": owner_id,
            "tool_call_id": tool_call_id,
            "summary": summary,
            "payload_json": json.dumps(payload, ensure_ascii=False),
            "status": "pending",
            "created_at": _now(),
            "decided_at": None,
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO agent_approvals(
                    id, task_id, owner_id, tool_call_id, summary,
                    payload_json, status, created_at, decided_at
                ) VALUES(
                    :id, :task_id, :owner_id, :tool_call_id, :summary,
                    :payload_json, :status, :created_at, :decided_at
                )
                """,
                row,
            )
        return self.get_approval(row["id"], owner_id) or row

    @staticmethod
    def _approval_public(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["payload"] = json.loads(item.pop("payload_json") or "{}")
        return item

    def get_approval(self, approval_id: str, owner_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM agent_approvals WHERE id = ? AND owner_id = ?",
                (approval_id, owner_id),
            ).fetchone()
        return self._approval_public(row) if row else None

    def list_approvals(self, task_id: str, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM agent_approvals
                WHERE task_id = ? AND owner_id = ?
                ORDER BY created_at ASC
                """,
                (task_id, owner_id),
            ).fetchall()
        return [self._approval_public(row) for row in rows]

    def decide_approval(
        self,
        approval_id: str,
        owner_id: str,
        *,
        decision: str,
    ) -> dict[str, Any] | None:
        if decision not in {"approved", "denied"}:
            raise ValueError("审批结果只能是 approved 或 denied")
        with self._connect() as db:
            db.execute(
                """
                UPDATE agent_approvals
                SET status = ?, decided_at = ?
                WHERE id = ? AND owner_id = ? AND status = 'pending'
                """,
                (decision, _now(), approval_id, owner_id),
            )
        return self.get_approval(approval_id, owner_id)

    # ------------------------------------------------------------------
    # File changes, terminal, MCP and skills
    # ------------------------------------------------------------------
    def record_change(
        self,
        owner_id: str,
        workspace_id: str,
        *,
        task_id: str | None,
        path: str,
        before_text: str,
        after_text: str,
        diff: str,
        tool_call_id: str | None = None,
        source: str = "file_tool",
        change_type: str = "modified",
        before_path: str = "",
        before_artifact: str = "",
        after_artifact: str = "",
        before_hash: str = "",
        after_hash: str = "",
    ) -> dict[str, Any]:
        row = {
            "id": _id("change"),
            "owner_id": owner_id,
            "workspace_id": workspace_id,
            "task_id": task_id,
            "tool_call_id": tool_call_id,
            "source": source,
            "change_type": change_type,
            "path": path,
            "before_path": before_path or path,
            "before_text": before_text,
            "after_text": after_text,
            "before_artifact": before_artifact,
            "after_artifact": after_artifact,
            "before_hash": before_hash,
            "after_hash": after_hash,
            "diff": diff,
            "status": "applied",
            "created_at": _now(),
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO agent_file_changes(
                    id, owner_id, workspace_id, task_id, tool_call_id,
                    source, change_type, path, before_path, before_text,
                    after_text, before_artifact, after_artifact, before_hash,
                    after_hash, diff, status, created_at
                ) VALUES(
                    :id, :owner_id, :workspace_id, :task_id, :tool_call_id,
                    :source, :change_type, :path, :before_path, :before_text,
                    :after_text, :before_artifact, :after_artifact, :before_hash,
                    :after_hash, :diff, :status, :created_at
                )
                """,
                row,
            )
        return row

    def list_changes(self, owner_id: str, workspace_id: str, *, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM agent_file_changes
                WHERE owner_id = ? AND workspace_id = ?
                ORDER BY created_at DESC LIMIT ?
                """,
                (owner_id, workspace_id, max(1, min(limit, 300))),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_change(self, change_id: str, owner_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM agent_file_changes WHERE id = ? AND owner_id = ?",
                (change_id, owner_id),
            ).fetchone()
        return dict(row) if row else None

    def list_task_changes(self, task_id: str, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM agent_file_changes
                WHERE task_id = ? AND owner_id = ?
                ORDER BY created_at DESC, rowid DESC
                """,
                (task_id, owner_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def mark_change_rolled_back(self, change_id: str, owner_id: str) -> None:
        with self._connect() as db:
            db.execute(
                "UPDATE agent_file_changes SET status = 'rolled_back' WHERE id = ? AND owner_id = ?",
                (change_id, owner_id),
            )

    def mark_change_accepted(self, change_id: str, owner_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            db.execute(
                "UPDATE agent_file_changes SET status = 'accepted' WHERE id = ? AND owner_id = ?",
                (change_id, owner_id),
            )
        return self.get_change(change_id, owner_id)

    def record_terminal(
        self,
        owner_id: str,
        workspace_id: str,
        *,
        task_id: str | None,
        command: str,
        cwd: str,
        stdout: str,
        stderr: str,
        exit_code: int | None,
        duration_ms: int,
    ) -> dict[str, Any]:
        row = {
            "id": _id("term"),
            "owner_id": owner_id,
            "workspace_id": workspace_id,
            "task_id": task_id,
            "command": command,
            "cwd": cwd,
            "stdout": stdout,
            "stderr": stderr,
            "exit_code": exit_code,
            "duration_ms": duration_ms,
            "created_at": _now(),
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO agent_terminal_history(
                    id, owner_id, workspace_id, task_id, command, cwd,
                    stdout, stderr, exit_code, duration_ms, created_at
                ) VALUES(
                    :id, :owner_id, :workspace_id, :task_id, :command, :cwd,
                    :stdout, :stderr, :exit_code, :duration_ms, :created_at
                )
                """,
                row,
            )
        return row

    def list_terminal(
        self,
        owner_id: str,
        workspace_id: str,
        *,
        limit: int = 60,
    ) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM agent_terminal_history
                WHERE owner_id = ? AND workspace_id = ?
                ORDER BY created_at DESC LIMIT ?
                """,
                (owner_id, workspace_id, max(1, min(limit, 200))),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_task_terminal(self, task_id: str, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM agent_terminal_history
                WHERE task_id = ? AND owner_id = ?
                ORDER BY created_at ASC
                """,
                (task_id, owner_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def create_mcp_server(
        self,
        owner_id: str,
        *,
        name: str,
        url: str,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        row = {
            "id": _id("mcp"),
            "owner_id": owner_id,
            "name": name.strip()[:80] or "MCP Server",
            "transport": "http",
            "url": url,
            "headers_json": json.dumps(headers or {}, ensure_ascii=False),
            "tools_json": "[]",
            "enabled": 1,
            "created_at": _now(),
            "updated_at": _now(),
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO agent_mcp_servers(
                    id, owner_id, name, transport, url, headers_json,
                    tools_json, enabled, created_at, updated_at
                ) VALUES(
                    :id, :owner_id, :name, :transport, :url, :headers_json,
                    :tools_json, :enabled, :created_at, :updated_at
                )
                """,
                row,
            )
        return self.get_mcp_server(row["id"], owner_id) or row

    @staticmethod
    def _mcp_public(row: sqlite3.Row, *, reveal_headers: bool = False) -> dict[str, Any]:
        item = dict(row)
        headers = json.loads(item.pop("headers_json") or "{}")
        item["headers"] = headers if reveal_headers else {
            key: "••••••" for key in headers
        }
        item["tools"] = json.loads(item.pop("tools_json") or "[]")
        item["enabled"] = bool(item["enabled"])
        return item

    def get_mcp_server(
        self,
        server_id: str,
        owner_id: str,
        *,
        reveal_headers: bool = False,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM agent_mcp_servers WHERE id = ? AND owner_id = ?",
                (server_id, owner_id),
            ).fetchone()
        return self._mcp_public(row, reveal_headers=reveal_headers) if row else None

    def list_mcp_servers(self, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM agent_mcp_servers WHERE owner_id = ? ORDER BY updated_at DESC",
                (owner_id,),
            ).fetchall()
        return [self._mcp_public(row) for row in rows]

    def update_mcp_tools(self, server_id: str, owner_id: str, tools: list[dict[str, Any]]) -> None:
        with self._connect() as db:
            db.execute(
                "UPDATE agent_mcp_servers SET tools_json = ?, updated_at = ? WHERE id = ? AND owner_id = ?",
                (json.dumps(tools, ensure_ascii=False), _now(), server_id, owner_id),
            )

    def upsert_skill(
        self,
        owner_id: str,
        *,
        name: str,
        description: str,
        content: str,
    ) -> dict[str, Any]:
        now = _now()
        with self._connect() as db:
            existing = db.execute(
                "SELECT id FROM agent_skills WHERE owner_id = ? AND name = ?",
                (owner_id, name),
            ).fetchone()
            if existing:
                db.execute(
                    """
                    UPDATE agent_skills
                    SET description = ?, content = ?, updated_at = ?
                    WHERE id = ? AND owner_id = ?
                    """,
                    (description, content, now, existing["id"], owner_id),
                )
                skill_id = existing["id"]
            else:
                skill_id = _id("skill")
                db.execute(
                    """
                    INSERT INTO agent_skills(
                        id, owner_id, name, description, content, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (skill_id, owner_id, name, description, content, now, now),
                )
        return next(item for item in self.list_skills(owner_id) if item["id"] == skill_id)

    def list_skills(self, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM agent_skills WHERE owner_id = ? ORDER BY updated_at DESC",
                (owner_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_skill(self, owner_id: str, name: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM agent_skills WHERE owner_id = ? AND name = ?",
                (owner_id, name),
            ).fetchone()
        return dict(row) if row else None
