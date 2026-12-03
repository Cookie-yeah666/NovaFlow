from __future__ import annotations

import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.auth.windows_security import restrict_windows_acl


class AuthControlError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class AuthControlStore:
    """Authentication state that must survive cloud_auth.db restores."""

    def __init__(self, path: Path, *, data_dir: Path | None = None) -> None:
        self.path = Path(path).expanduser().resolve()
        if data_dir is not None:
            formal = Path(data_dir).expanduser().resolve()
            if (
                self.path == formal
                or formal in self.path.parents
                or self.path in formal.parents
            ):
                raise ValueError("AuthControl 数据库不能与正式数据目录重叠")
        self._lock = threading.RLock()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def initialize(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            restrict_windows_acl(self.path.parent, directory=True)
            db = self._connect()
            try:
                db.execute("PRAGMA journal_mode = WAL")
                db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS auth_control_state (
                        singleton_id INTEGER PRIMARY KEY CHECK(singleton_id = 1),
                        authority_id TEXT NOT NULL,
                        epoch INTEGER NOT NULL CHECK(epoch >= 1),
                        restore_pending INTEGER NOT NULL DEFAULT 0
                            CHECK(restore_pending IN (0, 1)),
                        restore_reason TEXT NOT NULL DEFAULT '',
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                db.execute(
                    """
                    INSERT OR IGNORE INTO auth_control_state(
                        singleton_id, authority_id, epoch, restore_pending,
                        restore_reason, updated_at
                    ) VALUES (1, ?, 1, 0, '', ?)
                    """,
                    (f"authority_{uuid.uuid4().hex}", _now()),
                )
                db.commit()
            finally:
                db.close()
            restrict_windows_acl(self.path)

    def state(self) -> dict[str, object]:
        db = self._connect()
        try:
            row = db.execute(
                "SELECT * FROM auth_control_state WHERE singleton_id = 1"
            ).fetchone()
        finally:
            db.close()
        if row is None:
            raise AuthControlError("AuthControl 状态不存在")
        return dict(row)

    def current_epoch(self) -> int:
        state = self.state()
        if bool(state["restore_pending"]):
            raise AuthControlError("AuthControl 处于数据库恢复阻断状态")
        return int(state["epoch"])

    def current_identity(self) -> tuple[int, str]:
        state = self.state()
        if bool(state["restore_pending"]):
            raise AuthControlError("AuthControl 处于数据库恢复阻断状态")
        return int(state["epoch"]), str(state["authority_id"])

    def begin_restore(self, reason: str) -> int:
        with self._lock:
            db = self._connect()
            try:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    "SELECT epoch FROM auth_control_state WHERE singleton_id = 1"
                ).fetchone()
                if row is None:
                    raise AuthControlError("AuthControl 状态不存在")
                db.execute(
                    """
                    UPDATE auth_control_state
                    SET restore_pending = 1, restore_reason = ?, updated_at = ?
                    WHERE singleton_id = 1
                    """,
                    (reason[:200], _now()),
                )
                db.commit()
                return int(row["epoch"])
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

    def finalize_restore(self, cloud_auth_db: Path) -> int:
        database = Path(cloud_auth_db).resolve()
        with self._lock:
            control_db = self._connect()
            try:
                control_db.execute("BEGIN IMMEDIATE")
                row = control_db.execute(
                    "SELECT authority_id, epoch, restore_pending FROM auth_control_state "
                    "WHERE singleton_id = 1"
                ).fetchone()
                if row is None or not bool(row["restore_pending"]):
                    raise AuthControlError("AuthControl 未进入恢复阻断状态")
                next_epoch = int(row["epoch"]) + 1
                control_db.execute(
                    """
                    UPDATE auth_control_state
                    SET epoch = ?, updated_at = ?
                    WHERE singleton_id = 1
                    """,
                    (next_epoch, _now()),
                )
                control_db.commit()
            except Exception:
                control_db.rollback()
                raise
            finally:
                control_db.close()

            db = sqlite3.connect(database, isolation_level=None, timeout=10)
            db.row_factory = sqlite3.Row
            try:
                db.execute("PRAGMA foreign_keys = ON")
                db.execute("PRAGMA busy_timeout = 10000")
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    """
                    INSERT INTO cloud_auth_meta(meta_key, meta_value, updated_at)
                    VALUES ('auth_epoch', ?, ?)
                    ON CONFLICT(meta_key) DO UPDATE SET
                        meta_value = excluded.meta_value,
                        updated_at = excluded.updated_at
                    """,
                    (str(next_epoch), _now()),
                )
                db.execute(
                    """
                    INSERT INTO cloud_auth_meta(meta_key, meta_value, updated_at)
                    VALUES ('auth_authority_id', ?, ?)
                    ON CONFLICT(meta_key) DO UPDATE SET
                        meta_value = excluded.meta_value,
                        updated_at = excluded.updated_at
                    """,
                    (str(row["authority_id"]), _now()),
                )
                db.execute(
                    """
                    UPDATE cloud_sessions
                    SET revoked_at = COALESCE(revoked_at, ?),
                        revoke_reason = 'auth_restore'
                    """,
                    (_now(),),
                )
                db.execute(
                    """
                    UPDATE cloud_refresh_tokens
                    SET revoked_at = COALESCE(revoked_at, ?)
                    """,
                    (_now(),),
                )
                db.execute(
                    """
                    INSERT INTO login_logs(
                        event_id, event_type, result, detail_json, created_at
                    ) VALUES (?, 'auth_restore', 'sessions_revoked', '{}', ?)
                    """,
                    (f"log_{next_epoch}_{_now()}", _now()),
                )
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

            control_db = self._connect()
            try:
                control_db.execute("BEGIN IMMEDIATE")
                control_db.execute(
                    """
                    UPDATE auth_control_state
                    SET restore_pending = 0, restore_reason = '', updated_at = ?
                    WHERE singleton_id = 1
                    """,
                    (_now(),),
                )
                control_db.commit()
            except Exception:
                control_db.rollback()
                raise
            finally:
                control_db.close()
            return next_epoch
