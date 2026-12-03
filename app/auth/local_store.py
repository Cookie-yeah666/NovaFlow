from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.auth.models import AuthUser


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


DEFAULT_WORKSPACE_ORDER = [
    "today",
    "ai-chat",
    "calendar",
    "knowledge",
    "practice",
    "literature",
    "data",
    "internships",
    "career",
]

LEGACY_WORKSPACE_ORDER = [
    "today",
    "ai-chat",
    "calendar",
    "internships",
    "knowledge",
    "practice",
    "literature",
    "data",
    "career",
]

LEGACY_WORKSPACE_ORDER_FILTERED = [
    "today",
    "ai-chat",
    "calendar",
    "internships",
    "knowledge",
    "practice",
    "literature",
    "data",
    "career",
]

DEFAULT_PREFERENCES = {
    "version": 6,
    "visible_workspaces": list(DEFAULT_WORKSPACE_ORDER),
    "workspace_order": list(DEFAULT_WORKSPACE_ORDER),
    "today_layout": {
        "focus_action": {"visible": True, "order": 1, "width": 2, "height": 1},
        "focus_metric": {"visible": True, "order": 2, "width": 1, "height": 1},
        "schedule": {"visible": True, "order": 3, "width": 1, "height": 1},
        "wrong_books": {"visible": True, "order": 4, "width": 1, "height": 1},
        "documents": {"visible": True, "order": 5, "width": 1, "height": 1},
        "courses": {"visible": True, "order": 6, "width": 2, "height": 1},
        "tasks": {"visible": True, "order": 7, "width": 3, "height": 1},
    },
    "view_copy": {},
    "hidden_example_courses": [],
    "exam_countdown_mode": "next",
}


class LocalAccountStore:
    """Local account store with optional explicitly supplied demo credentials."""

    def __init__(
        self,
        path: Path,
        demo_credentials: tuple[str, str, str] | None = None,
    ) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        if demo_credentials is not None:
            self._seed_account(*demo_credentials)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def _init_schema(self) -> None:
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS local_users (
                    user_id TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL UNIQUE,
                    username TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    password_salt TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    email TEXT NOT NULL DEFAULT '',
                    college TEXT NOT NULL DEFAULT '',
                    major TEXT NOT NULL DEFAULT '',
                    preferences_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS local_sessions (
                    token TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_local_sessions_user
                    ON local_sessions(user_id);
                """
            )

    def _seed_account(
        self,
        student_id: str,
        password: str,
        display_name: str,
    ) -> None:
        with self._connect() as db:
            exists = db.execute(
                "SELECT * FROM local_users WHERE student_id = ?", (student_id,)
            ).fetchone()
            if exists:
                expected = self._hash_password(password, exists["password_salt"])
                if not hmac.compare_digest(expected, exists["password_hash"]):
                    salt = secrets.token_hex(16)
                    db.execute(
                        "UPDATE local_users SET password_salt = ?, password_hash = ?, "
                        "name = ?, display_name = ?, updated_at = ? WHERE student_id = ?",
                        (
                            salt,
                            self._hash_password(password, salt),
                            display_name,
                            display_name,
                            _now(),
                            student_id,
                        ),
                    )
                return
            salt = secrets.token_hex(16)
            digest = self._hash_password(password, salt)
            now = _now()
            db.execute(
                """
                INSERT INTO local_users(
                    user_id, student_id, username, name, display_name,
                    password_salt, password_hash, email, college, major,
                    preferences_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    student_id,
                    student_id,
                    student_id,
                    display_name,
                    display_name,
                    salt,
                    digest,
                    "",
                    "",
                    "",
                    json.dumps(DEFAULT_PREFERENCES, ensure_ascii=False),
                    now,
                    now,
                ),
            )

    @staticmethod
    def _hash_password(password: str, salt: str) -> str:
        return hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt), 120_000
        ).hex()

    def has_users(self) -> bool:
        with self._connect() as db:
            return db.execute("SELECT 1 FROM local_users LIMIT 1").fetchone() is not None

    def first_user_id(self) -> str:
        with self._connect() as db:
            row = db.execute(
                "SELECT user_id FROM local_users ORDER BY created_at, rowid LIMIT 1"
            ).fetchone()
        return str(row["user_id"]) if row else ""

    def create_initial_user(
        self,
        *,
        student_id: str,
        password: str,
        display_name: str,
    ) -> AuthUser:
        clean_student_id = student_id.strip()
        clean_display_name = display_name.strip()
        if not clean_student_id or not clean_display_name:
            raise ValueError("账号和显示名称不能为空")
        if len(password) < 8 or len(password) > 256:
            raise ValueError("密码长度必须为 8 至 256 个字符")
        salt = secrets.token_hex(16)
        now = _now()
        user_id = f"local_{uuid.uuid4().hex}"
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM local_users LIMIT 1").fetchone() is not None:
                db.rollback()
                raise ValueError("本机账号已经初始化")
            db.execute(
                """
                INSERT INTO local_users(
                    user_id, student_id, username, name, display_name,
                    password_salt, password_hash, email, college, major,
                    preferences_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, '', '', '', ?, ?, ?)
                """,
                (
                    user_id,
                    clean_student_id,
                    clean_student_id,
                    clean_display_name,
                    clean_display_name,
                    salt,
                    self._hash_password(password, salt),
                    json.dumps(DEFAULT_PREFERENCES, ensure_ascii=False),
                    now,
                    now,
                ),
            )
        return AuthUser(
            user_id=user_id,
            username=clean_student_id,
            name=clean_display_name,
            display_name=clean_display_name,
            role="student",
            student_id=clean_student_id,
            status="active",
            anonymous=False,
        )

    @staticmethod
    def _row_to_user(row: sqlite3.Row) -> AuthUser:
        return AuthUser(
            user_id=row["user_id"],
            username=row["username"],
            name=row["name"],
            display_name=row["display_name"],
            role="student",
            student_id=row["student_id"],
            email=row["email"] or None,
            college=row["college"] or None,
            major=row["major"] or None,
            status="active",
            anonymous=False,
        )

    def login(self, student_id: str, password: str) -> tuple[AuthUser, str] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM local_users WHERE student_id = ? OR username = ?",
                (student_id.strip(), student_id.strip()),
            ).fetchone()
            if row is None:
                return None
            digest = self._hash_password(password, row["password_salt"])
            if not hmac.compare_digest(digest, row["password_hash"]):
                return None
            token = secrets.token_urlsafe(32)
            db.execute(
                "INSERT INTO local_sessions(token, user_id, created_at) VALUES (?, ?, ?)",
                (token, row["user_id"], _now()),
            )
            return self._row_to_user(row), token

    def user_for_session(self, token: str | None) -> AuthUser | None:
        if not token:
            return None
        with self._connect() as db:
            row = db.execute(
                """
                SELECT u.* FROM local_sessions s
                JOIN local_users u ON u.user_id = s.user_id
                WHERE s.token = ?
                """,
                (token,),
            ).fetchone()
        return self._row_to_user(row) if row else None

    def logout(self, token: str | None) -> None:
        if not token:
            return
        with self._connect() as db:
            db.execute("DELETE FROM local_sessions WHERE token = ?", (token,))

    def update_profile(self, user_id: str, data: dict[str, Any]) -> AuthUser | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM local_users WHERE user_id = ?", (user_id,)
            ).fetchone()
            if row is None:
                return None
            merged = {**dict(row), **{key: value for key, value in data.items() if value is not None}}
            merged["updated_at"] = _now()
            db.execute(
                """
                UPDATE local_users SET
                    name = :name, display_name = :display_name, email = :email,
                    college = :college, major = :major, updated_at = :updated_at
                WHERE user_id = :user_id
                """,
                merged,
            )
            updated = db.execute(
                "SELECT * FROM local_users WHERE user_id = ?", (user_id,)
            ).fetchone()
        return self._row_to_user(updated)

    def preferences(self, user_id: str) -> dict[str, Any]:
        with self._connect() as db:
            row = db.execute(
                "SELECT preferences_json FROM local_users WHERE user_id = ?", (user_id,)
            ).fetchone()
        if row is None:
            return DEFAULT_PREFERENCES
        stored = json.loads(row["preferences_json"] or "{}")
        visible = list(
            stored.get("visible_workspaces", DEFAULT_PREFERENCES["visible_workspaces"])
        )
        if stored.get("version", 1) < 2 and "ai-chat" not in visible:
            visible.insert(1, "ai-chat")
        order = [
            key
            for key in stored.get("workspace_order", DEFAULT_PREFERENCES["workspace_order"])
            if key in DEFAULT_PREFERENCES["workspace_order"]
        ]
        if order == LEGACY_WORKSPACE_ORDER or order == LEGACY_WORKSPACE_ORDER_FILTERED:
            order = list(DEFAULT_WORKSPACE_ORDER)
        order.extend(
            key
            for key in DEFAULT_PREFERENCES["workspace_order"]
            if key not in order
        )
        return {
            "version": DEFAULT_PREFERENCES["version"],
            "visible_workspaces": visible,
            "workspace_order": order,
            "today_layout": {
                **DEFAULT_PREFERENCES["today_layout"],
                **stored.get("today_layout", {}),
            },
            "view_copy": stored.get("view_copy", {}),
            "hidden_example_courses": stored.get("hidden_example_courses", []),
            "exam_countdown_mode": stored.get("exam_countdown_mode", "next"),
        }

    def save_preferences(self, user_id: str, preferences: dict[str, Any]) -> dict[str, Any]:
        order = [
            key
            for key in preferences.get(
                "workspace_order", DEFAULT_PREFERENCES["workspace_order"]
            )
            if key in DEFAULT_PREFERENCES["workspace_order"]
        ]
        order.extend(
            key
            for key in DEFAULT_PREFERENCES["workspace_order"]
            if key not in order
        )
        merged = {
            "version": DEFAULT_PREFERENCES["version"],
            "visible_workspaces": preferences.get(
                "visible_workspaces", DEFAULT_PREFERENCES["visible_workspaces"]
            ),
            "workspace_order": order,
            "today_layout": {
                **DEFAULT_PREFERENCES["today_layout"],
                **preferences.get("today_layout", {}),
            },
            "view_copy": preferences.get(
                "view_copy", DEFAULT_PREFERENCES["view_copy"]
            ),
            "hidden_example_courses": preferences.get(
                "hidden_example_courses",
                DEFAULT_PREFERENCES["hidden_example_courses"],
            ),
            "exam_countdown_mode": preferences.get("exam_countdown_mode", "next"),
        }
        with self._connect() as db:
            db.execute(
                "UPDATE local_users SET preferences_json = ?, updated_at = ? WHERE user_id = ?",
                (json.dumps(merged, ensure_ascii=False), _now(), user_id),
            )
        return merged
