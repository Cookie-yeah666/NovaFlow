from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _id() -> str:
    return f"outbox-{uuid.uuid4().hex[:16]}"


def _row(value: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(value) if value is not None else None


class SyncStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _init_schema(self) -> None:
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS sync_records (
                    owner_id TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    project_id TEXT NOT NULL DEFAULT '',
                    revision INTEGER NOT NULL,
                    payload_json TEXT NOT NULL,
                    deleted_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    dirty INTEGER NOT NULL DEFAULT 1,
                    PRIMARY KEY(owner_id, entity_type, entity_id)
                );

                CREATE TABLE IF NOT EXISTS sync_outbox (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    project_id TEXT NOT NULL DEFAULT '',
                    revision INTEGER NOT NULL,
                    idempotency_key TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    deleted_at TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    sent_at TEXT NOT NULL DEFAULT '',
                    UNIQUE(owner_id, idempotency_key)
                );

                CREATE TABLE IF NOT EXISTS sync_conflicts (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    local_revision INTEGER NOT NULL,
                    remote_revision INTEGER NOT NULL,
                    local_payload_json TEXT NOT NULL,
                    remote_payload_json TEXT NOT NULL,
                    remote_device_id TEXT NOT NULL,
                    code TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'open',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sync_changes (
                    cursor INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    project_id TEXT NOT NULL DEFAULT '',
                    revision INTEGER NOT NULL,
                    payload_json TEXT NOT NULL,
                    deleted_at TEXT NOT NULL DEFAULT '',
                    device_id TEXT NOT NULL,
                    changed_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_sync_outbox_owner
                    ON sync_outbox(owner_id, status, created_at);
                CREATE INDEX IF NOT EXISTS idx_sync_changes_owner_cursor
                    ON sync_changes(owner_id, cursor);
                """
            )

    def get(
        self, owner_id: str, entity_type: str, entity_id: str
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                """
                SELECT * FROM sync_records
                WHERE owner_id = ? AND entity_type = ? AND entity_id = ?
                """,
                (owner_id, entity_type, entity_id),
            ).fetchone()
        return _row(row)

    def outbox_by_idempotency(
        self, owner_id: str, idempotency_key: str
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                """
                SELECT * FROM sync_outbox
                WHERE owner_id = ? AND idempotency_key = ?
                """,
                (owner_id, idempotency_key),
            ).fetchone()
        return _row(row)

    def enqueue(
        self,
        *,
        owner_id: str,
        device_id: str,
        entity_type: str,
        entity_id: str,
        project_id: str,
        revision: int,
        idempotency_key: str,
        payload_json: str,
        deleted_at: str,
    ) -> dict[str, Any]:
        outbox_id = _id()
        now = _now()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """
                INSERT INTO sync_records(
                    owner_id, entity_type, entity_id, project_id, revision,
                    payload_json, deleted_at, updated_at, device_id, dirty
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT(owner_id, entity_type, entity_id) DO UPDATE SET
                    project_id = excluded.project_id,
                    revision = excluded.revision,
                    payload_json = excluded.payload_json,
                    deleted_at = excluded.deleted_at,
                    updated_at = excluded.updated_at,
                    device_id = excluded.device_id,
                    dirty = 1
                """,
                (
                    owner_id,
                    entity_type,
                    entity_id,
                    project_id,
                    revision,
                    payload_json,
                    deleted_at,
                    now,
                    device_id,
                ),
            )
            db.execute(
                """
                INSERT INTO sync_outbox(
                    id, owner_id, device_id, entity_type, entity_id,
                    project_id, revision, idempotency_key, payload_json,
                    deleted_at, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                """,
                (
                    outbox_id,
                    owner_id,
                    device_id,
                    entity_type,
                    entity_id,
                    project_id,
                    revision,
                    idempotency_key,
                    payload_json,
                    deleted_at,
                    now,
                ),
            )
            cursor = db.execute(
                """
                INSERT INTO sync_changes(
                    owner_id, entity_type, entity_id, project_id, revision,
                    payload_json, deleted_at, device_id, changed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    owner_id,
                    entity_type,
                    entity_id,
                    project_id,
                    revision,
                    payload_json,
                    deleted_at,
                    device_id,
                    now,
                ),
            ).lastrowid
        return {
            "id": outbox_id,
            "owner_id": owner_id,
            "device_id": device_id,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "project_id": project_id,
            "revision": revision,
            "idempotency_key": idempotency_key,
            "payload_json": payload_json,
            "deleted_at": deleted_at,
            "status": "pending",
            "created_at": now,
            "cursor": int(cursor or 0),
            "duplicate": False,
        }

    def pending(self, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM sync_outbox
                WHERE owner_id = ? AND status = 'pending'
                ORDER BY created_at, id
                """,
                (owner_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def mark_sent(self, owner_id: str, outbox_ids: list[str]) -> None:
        if not outbox_ids:
            return
        placeholders = ",".join("?" for _ in outbox_ids)
        with self._connect() as db:
            db.execute(
                f"""
                UPDATE sync_outbox SET status = 'sent', sent_at = ?
                WHERE owner_id = ? AND id IN ({placeholders})
                """,
                (_now(), owner_id, *outbox_ids),
            )
            db.execute(
                """
                UPDATE sync_records SET dirty = 0
                WHERE owner_id = ? AND (entity_type, entity_id) IN (
                    SELECT entity_type, entity_id FROM sync_outbox
                    WHERE owner_id = ? AND id IN ({})
                )
                """.format(placeholders),
                (owner_id, owner_id, *outbox_ids),
            )

    def apply_remote(
        self,
        *,
        owner_id: str,
        entity_type: str,
        entity_id: str,
        project_id: str,
        revision: int,
        payload_json: str,
        deleted_at: str,
        device_id: str,
    ) -> dict[str, Any]:
        now = _now()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """
                INSERT INTO sync_records(
                    owner_id, entity_type, entity_id, project_id, revision,
                    payload_json, deleted_at, updated_at, device_id, dirty
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                ON CONFLICT(owner_id, entity_type, entity_id) DO UPDATE SET
                    project_id = excluded.project_id,
                    revision = excluded.revision,
                    payload_json = excluded.payload_json,
                    deleted_at = excluded.deleted_at,
                    updated_at = excluded.updated_at,
                    device_id = excluded.device_id,
                    dirty = 0
                """,
                (
                    owner_id,
                    entity_type,
                    entity_id,
                    project_id,
                    revision,
                    payload_json,
                    deleted_at,
                    now,
                    device_id,
                ),
            )
            cursor = db.execute(
                """
                INSERT INTO sync_changes(
                    owner_id, entity_type, entity_id, project_id, revision,
                    payload_json, deleted_at, device_id, changed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    owner_id,
                    entity_type,
                    entity_id,
                    project_id,
                    revision,
                    payload_json,
                    deleted_at,
                    device_id,
                    now,
                ),
            ).lastrowid
        return {
            "owner_id": owner_id,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "project_id": project_id,
            "revision": revision,
            "payload_json": payload_json,
            "deleted_at": deleted_at,
            "device_id": device_id,
            "cursor": int(cursor or 0),
        }

    def add_conflict(
        self,
        *,
        owner_id: str,
        entity_type: str,
        entity_id: str,
        local: dict[str, Any],
        remote_revision: int,
        remote_payload_json: str,
        remote_device_id: str,
        code: str,
    ) -> dict[str, Any]:
        conflict = {
            "id": f"conflict-{uuid.uuid4().hex[:16]}",
            "owner_id": owner_id,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "local_revision": int(local["revision"]),
            "remote_revision": int(remote_revision),
            "local_payload_json": str(local["payload_json"]),
            "remote_payload_json": remote_payload_json,
            "remote_device_id": remote_device_id,
            "code": code,
            "status": "open",
            "created_at": _now(),
        }
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO sync_conflicts(
                    id, owner_id, entity_type, entity_id, local_revision,
                    remote_revision, local_payload_json, remote_payload_json,
                    remote_device_id, code, status, created_at
                ) VALUES (
                    :id, :owner_id, :entity_type, :entity_id, :local_revision,
                    :remote_revision, :local_payload_json, :remote_payload_json,
                    :remote_device_id, :code, :status, :created_at
                )
                """,
                conflict,
            )
        return conflict

    def conflicts(self, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM sync_conflicts
                WHERE owner_id = ? AND status = 'open'
                ORDER BY created_at DESC
                """,
                (owner_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def pull(self, owner_id: str, cursor: int, limit: int = 200) -> dict[str, Any]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM sync_changes
                WHERE owner_id = ? AND cursor > ?
                ORDER BY cursor
                LIMIT ?
                """,
                (owner_id, max(0, cursor), max(1, min(1000, limit))),
            ).fetchall()
        items = [dict(row) for row in rows]
        return {
            "items": items,
            "cursor": items[-1]["cursor"] if items else max(0, cursor),
        }
