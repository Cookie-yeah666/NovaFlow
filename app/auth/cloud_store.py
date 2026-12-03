from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.auth.windows_security import restrict_windows_acl
from app.desktop.migrations import DatabaseMigration

if TYPE_CHECKING:
    from app.config import Settings


CLOUD_AUTH_SCHEMA_VERSION = 5

CLOUD_AUTH_TABLES = (
    "cloud_auth_meta",
    "cloud_invite_codes",
    "auth_rate_limits",
    "cloud_credentials",
    "cloud_devices",
    "cloud_identities",
    "cloud_refresh_tokens",
    "cloud_sessions",
    "cloud_users",
    "cloud_username_history",
    "legacy_identity_links",
    "legacy_data_migration_batches",
    "legacy_data_migration_files",
    "legacy_data_migration_steps",
    "legacy_migration_codes",
    "login_logs",
    "verification_codes",
)


CLOUD_AUTH_MIGRATION_1 = [
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS cloud_users (
            user_id TEXT PRIMARY KEY,
            status TEXT NOT NULL CHECK(
                status IN ('active', 'pending', 'locked', 'disabled', 'deleted')
            ),
            display_name TEXT NOT NULL DEFAULT '',
            school_code TEXT NOT NULL DEFAULT '',
            student_id TEXT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT NULL
        )
        """,
    ),
    (
        1,
        """
        CREATE UNIQUE INDEX IF NOT EXISTS ux_cloud_users_school_student_live
        ON cloud_users(school_code, student_id)
        WHERE student_id IS NOT NULL AND deleted_at IS NULL
        """,
    ),
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS cloud_credentials (
            user_id TEXT PRIMARY KEY REFERENCES cloud_users(user_id) ON DELETE RESTRICT,
            password_hash TEXT NOT NULL,
            algorithm TEXT NOT NULL DEFAULT 'argon2id' CHECK(algorithm = 'argon2id'),
            password_version INTEGER NOT NULL,
            failed_attempts INTEGER NOT NULL DEFAULT 0,
            locked_until TEXT NULL,
            password_changed_at TEXT NOT NULL
        )
        """,
    ),
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS cloud_identities (
            identity_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES cloud_users(user_id) ON DELETE RESTRICT,
            provider TEXT NOT NULL CHECK(
                provider IN ('email', 'phone', 'username', 'github', 'wechat', 'qq', 'apple')
            ),
            subject TEXT NOT NULL,
            normalized_identifier TEXT NOT NULL,
            verified_at TEXT NULL,
            created_at TEXT NOT NULL,
            revoked_at TEXT NULL
        )
        """,
    ),
    (
        1,
        """
        CREATE UNIQUE INDEX IF NOT EXISTS ux_cloud_identities_provider_subject
        ON cloud_identities(provider, subject)
        """,
    ),
    (
        1,
        """
        CREATE UNIQUE INDEX IF NOT EXISTS ux_cloud_identities_live_identifier
        ON cloud_identities(provider, normalized_identifier)
        WHERE revoked_at IS NULL
        """,
    ),
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS cloud_sessions (
            session_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES cloud_users(user_id) ON DELETE RESTRICT,
            device_id TEXT NULL,
            access_token_hash TEXT NOT NULL UNIQUE,
            csrf_secret_hash TEXT NULL,
            created_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            revoked_at TEXT NULL,
            revoke_reason TEXT NOT NULL DEFAULT ''
        )
        """,
    ),
    (
        1,
        "CREATE INDEX IF NOT EXISTS idx_cloud_sessions_user ON cloud_sessions(user_id, expires_at)",
    ),
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS cloud_refresh_tokens (
            refresh_id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL REFERENCES cloud_sessions(session_id) ON DELETE RESTRICT,
            family_id TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            parent_refresh_id TEXT NULL,
            issued_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            used_at TEXT NULL,
            revoked_at TEXT NULL
        )
        """,
    ),
    (
        1,
        "CREATE INDEX IF NOT EXISTS idx_cloud_refresh_family ON cloud_refresh_tokens(family_id)",
    ),
    (
        1,
        "CREATE INDEX IF NOT EXISTS idx_cloud_refresh_session ON cloud_refresh_tokens(session_id)",
    ),
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS cloud_devices (
            device_id TEXT NOT NULL,
            user_id TEXT NOT NULL REFERENCES cloud_users(user_id) ON DELETE RESTRICT,
            device_name TEXT NOT NULL,
            platform TEXT NOT NULL,
            first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            revoked_at TEXT NULL,
            PRIMARY KEY(device_id, user_id)
        )
        """,
    ),
    (
        1,
        "CREATE INDEX IF NOT EXISTS idx_cloud_devices_user ON cloud_devices(user_id, last_seen_at)",
    ),
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS verification_codes (
            code_id TEXT PRIMARY KEY,
            purpose TEXT NOT NULL CHECK(purpose IN ('register', 'login', 'reset', 'bind')),
            channel TEXT NOT NULL CHECK(channel IN ('email', 'phone')),
            identifier_hash TEXT NOT NULL,
            code_hash TEXT NOT NULL,
            attempt_count INTEGER NOT NULL DEFAULT 0,
            expires_at TEXT NOT NULL,
            consumed_at TEXT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ),
    (
        1,
        """
        CREATE INDEX IF NOT EXISTS idx_verification_codes_lookup
        ON verification_codes(purpose, channel, identifier_hash, created_at)
        """,
    ),
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS login_logs (
            event_id TEXT PRIMARY KEY,
            user_id TEXT NULL REFERENCES cloud_users(user_id) ON DELETE SET NULL,
            session_id TEXT NULL,
            device_id TEXT NULL,
            event_type TEXT NOT NULL,
            result TEXT NOT NULL,
            ip_hash TEXT NOT NULL DEFAULT '',
            user_agent_hash TEXT NOT NULL DEFAULT '',
            detail_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        )
        """,
    ),
    (
        1,
        "CREATE INDEX IF NOT EXISTS idx_login_logs_user_time ON login_logs(user_id, created_at)",
    ),
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS legacy_identity_links (
            link_id TEXT PRIMARY KEY,
            source_scope TEXT NOT NULL,
            legacy_user_id TEXT NOT NULL,
            legacy_student_id TEXT NULL,
            legacy_username TEXT NULL,
            cloud_user_id TEXT NOT NULL REFERENCES cloud_users(user_id) ON DELETE RESTRICT,
            status TEXT NOT NULL CHECK(
                status IN ('candidate', 'confirmed', 'conflict', 'rejected')
            ),
            proof_method TEXT NOT NULL DEFAULT '',
            proof_hash TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            confirmed_at TEXT NULL,
            CHECK(
                status <> 'confirmed' OR (
                    confirmed_at IS NOT NULL
                    AND length(proof_method) > 0
                    AND length(proof_hash) > 0
                )
            )
        )
        """,
    ),
    (
        1,
        """
        CREATE UNIQUE INDEX IF NOT EXISTS ux_legacy_identity_candidate
        ON legacy_identity_links(source_scope, legacy_user_id, cloud_user_id)
        """,
    ),
    (
        1,
        """
        CREATE UNIQUE INDEX IF NOT EXISTS ux_legacy_identity_confirmed_claim
        ON legacy_identity_links(source_scope, legacy_user_id)
        WHERE status = 'confirmed'
        """,
    ),
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS cloud_username_history (
            username TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES cloud_users(user_id) ON DELETE RESTRICT,
            released_at TEXT NOT NULL,
            reusable_at TEXT NOT NULL
        )
        """,
    ),
    (
        1,
        "CREATE INDEX IF NOT EXISTS idx_cloud_username_history_user ON cloud_username_history(user_id)",
    ),
]

CLOUD_AUTH_MIGRATION_2 = [
    (
        2,
        """
        CREATE TABLE IF NOT EXISTS cloud_auth_meta (
            meta_key TEXT PRIMARY KEY,
            meta_value TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
    ),
    (
        2,
        """
        INSERT OR IGNORE INTO cloud_auth_meta(meta_key, meta_value, updated_at)
        VALUES ('auth_epoch', '0', '1970-01-01T00:00:00+00:00')
        """,
    ),
    (
        2,
        """
        INSERT OR IGNORE INTO cloud_auth_meta(meta_key, meta_value, updated_at)
        VALUES ('auth_authority_id', '', '1970-01-01T00:00:00+00:00')
        """,
    ),
    (
        2,
        """
        ALTER TABLE cloud_sessions
        ADD COLUMN auth_epoch INTEGER NOT NULL DEFAULT 0
        """,
    ),
    (
        2,
        """
        ALTER TABLE cloud_refresh_tokens
        ADD COLUMN auth_epoch INTEGER NOT NULL DEFAULT 0
        """,
    ),
    (
        2,
        """
        CREATE TABLE IF NOT EXISTS auth_rate_limits (
            rate_key TEXT PRIMARY KEY,
            window_start INTEGER NOT NULL,
            attempt_count INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
    ),
    (
        2,
        """
        CREATE INDEX IF NOT EXISTS idx_auth_rate_limits_expiry
        ON auth_rate_limits(expires_at)
        """,
    ),
]

CLOUD_AUTH_MIGRATION_3 = [
    (
        3,
        """
        CREATE TABLE IF NOT EXISTS legacy_migration_codes (
            code_id TEXT PRIMARY KEY,
            source_scope TEXT NOT NULL,
            legacy_user_id TEXT NOT NULL,
            cloud_user_id TEXT NOT NULL REFERENCES cloud_users(user_id) ON DELETE RESTRICT,
            device_id TEXT NOT NULL,
            code_hash TEXT NOT NULL,
            status TEXT NOT NULL CHECK(
                status IN ('active', 'consumed', 'revoked', 'expired')
            ),
            attempt_count INTEGER NOT NULL DEFAULT 0,
            expires_at TEXT NOT NULL,
            consumed_at TEXT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ),
    (
        3,
        """
        CREATE UNIQUE INDEX IF NOT EXISTS ux_legacy_migration_code_active
        ON legacy_migration_codes(source_scope, legacy_user_id)
        WHERE status = 'active'
        """,
    ),
    (
        3,
        "CREATE INDEX IF NOT EXISTS idx_legacy_migration_code_expiry "
        "ON legacy_migration_codes(status, expires_at)",
    ),
]

CLOUD_AUTH_MIGRATION_4 = [
    (
        4,
        """
        CREATE TABLE IF NOT EXISTS legacy_data_migration_batches (
            batch_id TEXT PRIMARY KEY,
            source_scope TEXT NOT NULL,
            source_root TEXT NOT NULL,
            target_root TEXT NOT NULL,
            status TEXT NOT NULL CHECK(
                status IN (
                    'pending', 'running', 'partially_completed',
                    'completed', 'failed', 'rollback_required', 'rolled_back'
                )
            ),
            rule_version TEXT NOT NULL,
            source_manifest_json TEXT NOT NULL,
            target_initial_manifest_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            started_at TEXT NULL,
            completed_at TEXT NULL,
            failure_reason TEXT NOT NULL DEFAULT ''
        )
        """,
    ),
    (
        4,
        """
        CREATE TABLE IF NOT EXISTS legacy_data_migration_steps (
            step_id TEXT PRIMARY KEY,
            batch_id TEXT NOT NULL
                REFERENCES legacy_data_migration_batches(batch_id)
                ON DELETE RESTRICT,
            database_name TEXT NOT NULL,
            table_name TEXT NOT NULL,
            old_owner_id TEXT NOT NULL,
            new_owner_id TEXT NOT NULL,
            status TEXT NOT NULL CHECK(
                status IN ('pending', 'running', 'completed', 'failed', 'rolled_back', 'skipped')
            ),
            expected_rows INTEGER NOT NULL,
            before_rows INTEGER NOT NULL DEFAULT 0,
            updated_rows INTEGER NOT NULL DEFAULT 0,
            after_rows INTEGER NOT NULL DEFAULT 0,
            error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            started_at TEXT NULL,
            completed_at TEXT NULL,
            UNIQUE(
                batch_id, database_name, table_name, old_owner_id, new_owner_id
            )
        )
        """,
    ),
    (
        4,
        """
        CREATE INDEX IF NOT EXISTS idx_legacy_migration_steps_batch
        ON legacy_data_migration_steps(batch_id, database_name, status)
        """,
    ),
    (
        4,
        """
        CREATE TABLE IF NOT EXISTS legacy_data_migration_files (
            batch_id TEXT NOT NULL
                REFERENCES legacy_data_migration_batches(batch_id)
                ON DELETE RESTRICT,
            relative_path TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            reference_count INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL CHECK(status IN ('pending', 'verified', 'missing', 'failed')),
            PRIMARY KEY(batch_id, relative_path)
        )
        """,
    ),
]


CLOUD_AUTH_MIGRATION_5 = [
    (
        5,
        """
        CREATE TABLE IF NOT EXISTS cloud_invite_codes (
            invite_id TEXT PRIMARY KEY,
            label TEXT NOT NULL UNIQUE,
            code_hash TEXT NOT NULL UNIQUE,
            code_hint TEXT NOT NULL,
            status TEXT NOT NULL CHECK(
                status IN ('active', 'disabled', 'claimed')
            ),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            claimed_at TEXT NULL,
            claimed_by_user_id TEXT NULL
                REFERENCES cloud_users(user_id) ON DELETE RESTRICT,
            CHECK(
                (status = 'claimed' AND claimed_at IS NOT NULL
                    AND claimed_by_user_id IS NOT NULL)
                OR
                (status <> 'claimed' AND claimed_at IS NULL
                    AND claimed_by_user_id IS NULL)
            )
        )
        """,
    ),
    (
        5,
        "CREATE INDEX IF NOT EXISTS idx_cloud_invite_codes_status "
        "ON cloud_invite_codes(status, created_at)",
    ),
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class CloudAuthStore:
    """Cloud Auth schema owner.

    Batch 1 deliberately provides storage initialization only. Authentication
    routes and owner-data migration remain separate feature-gated batches.
    """

    def __init__(self, path: Path, checkpoint_dir: Path) -> None:
        self.path = Path(path).resolve()
        self.checkpoint_dir = Path(checkpoint_dir).resolve()
        self._lock = threading.RLock()
        self._last_pre_recovery_point: Path | None = None
        self._last_post_recovery_point: Path | None = None

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def _ensure_database_file(self) -> bool:
        existed = self.path.is_file()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=10)
        try:
            db.execute("PRAGMA journal_mode = WAL")
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA busy_timeout = 10000")
            db.commit()
        finally:
            db.close()
        restrict_windows_acl(self.path)
        return existed

    def _schema_is_current(self) -> bool:
        db = self._connect()
        try:
            version = int(db.execute("PRAGMA user_version").fetchone()[0])
            tables = {
                row[0]
                for row in db.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            }
        finally:
            db.close()
        return version == CLOUD_AUTH_SCHEMA_VERSION and tables == set(
            CLOUD_AUTH_TABLES
        )

    def _latest_recovery_point(self, phase: str) -> Path | None:
        if not self.checkpoint_dir.is_dir():
            return None
        candidates = sorted(
            path
            for path in self.checkpoint_dir.iterdir()
            if path.is_dir() and path.name.startswith(f"batch1-{phase}-")
        )
        return candidates[-1] if candidates else None

    def _package_recovery_point(
        self,
        checkpoint: Path,
        *,
        phase: str,
        database_existed: bool,
    ) -> Path:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        target = self.checkpoint_dir / f"batch1-{phase}-{stamp}"
        target.mkdir(parents=True, exist_ok=False)
        restrict_windows_acl(target, directory=True)
        database_dir = target / "databases"
        database_dir.mkdir()
        database_target = database_dir / "cloud_auth.db"
        shutil.move(str(checkpoint), database_target)
        restrict_windows_acl(database_target)

        db = sqlite3.connect(
            database_target.resolve().as_uri() + "?mode=ro", uri=True
        )
        try:
            quick_check = db.execute("PRAGMA quick_check").fetchall()
            foreign_keys = db.execute("PRAGMA foreign_key_check").fetchall()
            user_version = int(db.execute("PRAGMA user_version").fetchone()[0])
            tables = [
                row[0]
                for row in db.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                ).fetchall()
            ]
        finally:
            db.close()
        if quick_check != [("ok",)] or foreign_keys:
            raise RuntimeError(f"Cloud Auth recovery point validation failed: {phase}")

        checks = {
            "phase": phase,
            "database_existed_before_batch1": database_existed,
            "schema_version": user_version,
            "quick_check": "ok",
            "foreign_key_violations": len(foreign_keys),
            "tables": tables,
            "generated_at": _now(),
        }
        (target / "checks.json").write_text(
            json.dumps(checks, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (target / "restore-instructions.md").write_text(
            "# Cloud Auth Recovery Point\n\n"
            "1. Stop all Cloud Auth writers.\n"
            "2. Verify `sha256sums.txt`.\n"
            "3. Restore `databases/cloud_auth.db` into an isolated drill directory.\n"
            "4. Run `PRAGMA quick_check` and `PRAGMA foreign_key_check`.\n"
            "5. Never overwrite legacy `auth.db` with this recovery point.\n",
            encoding="utf-8",
        )

        files = []
        for path in sorted(target.rglob("*")):
            if path.is_file() and path.name not in {"manifest.json", "sha256sums.txt"}:
                files.append(
                    {
                        "relative_path": path.relative_to(target).as_posix(),
                        "size": path.stat().st_size,
                        "sha256": _sha256(path),
                    }
                )
        manifest = {
            "recovery_point_id": target.name,
            "phase": phase,
            "generated_at": _now(),
            "files": files,
        }
        (target / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        sums = [
            f"{_sha256(path)}  {path.relative_to(target).as_posix()}"
            for path in sorted(target.rglob("*"))
            if path.is_file() and path.name != "sha256sums.txt"
        ]
        (target / "sha256sums.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
        return target

    def initialize(self) -> dict[str, Any]:
        with self._lock:
            self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
            restrict_windows_acl(self.checkpoint_dir, directory=True)
            database_existed = self._ensure_database_file()
            if database_existed and self._schema_is_current():
                self._last_pre_recovery_point = self._latest_recovery_point("pre")
                self._last_post_recovery_point = self._latest_recovery_point("post")
                return self.status()
            migration = DatabaseMigration(
                self.path,
                self.checkpoint_dir / ".migration-checkpoints",
            )
            result = migration.migrate(
                CLOUD_AUTH_SCHEMA_VERSION,
                [
                    *CLOUD_AUTH_MIGRATION_1,
                    *CLOUD_AUTH_MIGRATION_2,
                    *CLOUD_AUTH_MIGRATION_3,
                    *CLOUD_AUTH_MIGRATION_4,
                    *CLOUD_AUTH_MIGRATION_5,
                ],
            )
            pre = self._package_recovery_point(
                Path(result["checkpoint"]),
                phase="pre",
                database_existed=database_existed,
            )
            post_checkpoint = migration.checkpoint()
            post = self._package_recovery_point(
                post_checkpoint,
                phase="post",
                database_existed=database_existed,
            )
            self._last_pre_recovery_point = pre
            self._last_post_recovery_point = post
            return self.status()

    def status(self) -> dict[str, Any]:
        db = self._connect()
        try:
            quick_check = db.execute("PRAGMA quick_check").fetchone()
            schema_version = int(db.execute("PRAGMA user_version").fetchone()[0])
            tables = [
                row[0]
                for row in db.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                ).fetchall()
            ]
        finally:
            db.close()
        pre_recovery_point = self._last_pre_recovery_point
        post_recovery_point = self._last_post_recovery_point
        if pre_recovery_point is None:
            pre_recovery_point = self._latest_recovery_point("pre")
        if post_recovery_point is None:
            post_recovery_point = self._latest_recovery_point("post")
        return {
            "database_path": str(self.path),
            "schema_version": schema_version,
            "integrity": str(quick_check[0] if quick_check else ""),
            "tables": tables,
            "pre_recovery_point": (
                str(pre_recovery_point)
                if pre_recovery_point is not None
                else ""
            ),
            "post_recovery_point": (
                str(post_recovery_point)
                if post_recovery_point is not None
                else ""
            ),
        }


def initialize_cloud_auth(settings: "Settings") -> CloudAuthStore | None:
    if not settings.cloud_auth_enabled:
        return None
    store = CloudAuthStore(
        settings.cloud_auth_db_path,
        settings.cloud_auth_checkpoint_path,
    )
    store.initialize()
    return store
