from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

from app.auth.cloud_store import CloudAuthStore
from app.auth.control import AuthControlError, AuthControlStore
from app.config import Settings
from app.core.exceptions import CampusAgentError


_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_PHONE_PATTERN = re.compile(r"^\+?[0-9]{6,20}$")
_SCOPE_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{3,200}$")


class LegacyMigrationError(CampusAgentError):
    code = "legacy_migration_error"
    status_code = 400
    message = "旧账号迁移失败"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(value: datetime | None = None) -> str:
    return (value or _now()).isoformat(timespec="seconds")


def _readonly_connection(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(
        Path(path).resolve().as_uri() + "?mode=ro",
        uri=True,
        timeout=10,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    return connection


def _table_columns(connection: sqlite3.Connection, table: str) -> set[str]:
    escaped = table.replace('"', '""')
    return {
        str(row[1])
        for row in connection.execute(f'PRAGMA table_info("{escaped}")').fetchall()
    }


def _business_tables(connection: sqlite3.Connection) -> list[str]:
    tables = [
        str(row[0])
        for row in connection.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    ]
    return [
        table
        for table in tables
        if "owner_id" in _table_columns(connection, table)
    ]


class LegacyMigrationService:
    """Isolated Batch 3A migration analysis and confirmation service."""

    def __init__(
        self,
        settings: Settings,
        store: CloudAuthStore,
        auth_control: AuthControlStore | None = None,
    ) -> None:
        self.settings = settings
        self.store = store
        self.auth_control = auth_control or AuthControlStore(
            settings.cloud_auth_control_db_path,
            data_dir=settings.data_dir,
        )
        self.code_hasher = PasswordHasher(
            time_cost=2,
            memory_cost=19_456,
            parallelism=1,
            hash_len=32,
            salt_len=16,
            type=Type.ID,
        )
        self._control_error: str | None = None
        self._initialize_auth_control()

    def _initialize_auth_control(self) -> None:
        try:
            self.auth_control.initialize()
            epoch, authority = self.auth_control.current_identity()
            db = sqlite3.connect(self.store.path, timeout=10, isolation_level=None)
            db.row_factory = sqlite3.Row
            try:
                db.execute("PRAGMA busy_timeout = 10000")
                db.execute("BEGIN IMMEDIATE")
                rows = db.execute(
                    "SELECT meta_key, meta_value FROM cloud_auth_meta "
                    "WHERE meta_key IN ('auth_epoch', 'auth_authority_id')"
                ).fetchall()
                metadata = {row["meta_key"]: row["meta_value"] for row in rows}
                stored_epoch = int(metadata.get("auth_epoch", "0"))
                stored_authority = str(metadata.get("auth_authority_id", ""))
                if stored_epoch == 0 or not stored_authority:
                    db.execute(
                        """
                        INSERT INTO cloud_auth_meta(meta_key, meta_value, updated_at)
                        VALUES ('auth_epoch', ?, ?)
                        ON CONFLICT(meta_key) DO UPDATE SET
                            meta_value = excluded.meta_value,
                            updated_at = excluded.updated_at
                        """,
                        (str(epoch), _stamp()),
                    )
                    db.execute(
                        """
                        INSERT INTO cloud_auth_meta(meta_key, meta_value, updated_at)
                        VALUES ('auth_authority_id', ?, ?)
                        ON CONFLICT(meta_key) DO UPDATE SET
                            meta_value = excluded.meta_value,
                            updated_at = excluded.updated_at
                        """,
                        (authority, _stamp()),
                    )
                elif stored_epoch != epoch or stored_authority != authority:
                    raise AuthControlError("迁移库与 AuthControl Epoch 不一致")
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()
        except (AuthControlError, OSError, sqlite3.DatabaseError) as exc:
            self._control_error = str(exc)

    def _assert_auth_epoch(self, db: sqlite3.Connection) -> None:
        if self._control_error is not None:
            raise LegacyMigrationError(
                "认证安全状态不可用",
                code="legacy_auth_epoch_invalid",
                status_code=503,
            )
        try:
            epoch, authority = self.auth_control.current_identity()
        except (AuthControlError, OSError, sqlite3.DatabaseError) as exc:
            self._control_error = str(exc)
            raise LegacyMigrationError(
                "认证安全状态不可用",
                code="legacy_auth_epoch_invalid",
                status_code=503,
            ) from exc
        rows = db.execute(
            "SELECT meta_key, meta_value FROM cloud_auth_meta "
            "WHERE meta_key IN ('auth_epoch', 'auth_authority_id')"
        ).fetchall()
        metadata = {row["meta_key"]: row["meta_value"] for row in rows}
        if (
            int(metadata.get("auth_epoch", "0")) != epoch
            or str(metadata.get("auth_authority_id", "")) != authority
        ):
            self._control_error = "cloud_auth.db epoch mismatch"
            raise LegacyMigrationError(
                "认证代际不一致，旧账号迁移已阻断",
                code="legacy_auth_epoch_invalid",
                status_code=503,
            )

    @staticmethod
    def _validate_scope(source_scope: str) -> str:
        value = source_scope.strip()
        if not _SCOPE_PATTERN.fullmatch(value):
            raise LegacyMigrationError(
                "source_scope 格式无效",
                code="legacy_source_scope_invalid",
                status_code=422,
            )
        return value

    def _legacy_users(self) -> list[dict[str, Any]]:
        path = self.settings.auth_db_path
        if not path.is_file():
            raise LegacyMigrationError(
                "旧账号数据库不存在",
                code="legacy_auth_database_missing",
                status_code=404,
            )
        db = _readonly_connection(path)
        try:
            columns = _table_columns(db, "local_users")
            if "user_id" not in columns:
                raise LegacyMigrationError(
                    "旧账号表缺少 user_id",
                    code="legacy_auth_schema_invalid",
                    status_code=422,
                )

            def selected(name: str) -> str:
                return f'"{name}"' if name in columns else "NULL"

            rows = db.execute(
                "SELECT "
                f'{selected("user_id")} AS user_id, '
                f'{selected("student_id")} AS student_id, '
                f'{selected("username")} AS username, '
                f'{selected("email")} AS email, '
                f'{selected("phone")} AS phone, '
                f'{selected("display_name")} AS display_name '
                "FROM local_users ORDER BY user_id"
            ).fetchall()
        finally:
            db.close()
        return [dict(row) for row in rows]

    def _business_reference_report(
        self,
    ) -> tuple[dict[str, dict[str, int]], dict[str, list[dict[str, Any]]], set[str]]:
        database_names = (
            self.settings.learning_db,
            self.settings.exams_db,
            self.settings.library_db,
            "literature.db",
            self.settings.agent_db,
            self.settings.sync_db,
        )
        totals: dict[str, dict[str, int]] = defaultdict(dict)
        table_counts: dict[str, list[dict[str, Any]]] = defaultdict(list)
        owners: set[str] = set()
        for database_name in database_names:
            path = self.settings.data_dir / database_name
            if not path.is_file():
                continue
            db = _readonly_connection(path)
            try:
                for table in _business_tables(db):
                    escaped = table.replace('"', '""')
                    rows = db.execute(
                        f'SELECT owner_id, COUNT(*) AS count FROM "{escaped}" '
                        "WHERE owner_id IS NOT NULL AND owner_id <> '' "
                        "GROUP BY owner_id"
                    ).fetchall()
                    if not rows:
                        continue
                    table_counts[database_name].append(
                        {
                            "table": table,
                            "owner_rows": {
                                str(row["owner_id"]): int(row["count"])
                                for row in rows
                            },
                        }
                    )
                    for row in rows:
                        owner_id = str(row["owner_id"])
                        owners.add(owner_id)
                        totals[owner_id][database_name] = (
                            totals[owner_id].get(database_name, 0)
                            + int(row["count"])
                        )
            finally:
                db.close()
        return totals, table_counts, owners

    def _cloud_candidates(
        self,
        users: list[dict[str, Any]],
    ) -> dict[str, list[str]]:
        identifiers: dict[str, list[str]] = {}
        for user in users:
            values: list[tuple[str, str]] = []
            username = str(user.get("username") or "").strip().casefold()
            email = str(user.get("email") or "").strip().casefold()
            phone = re.sub(r"[\s-]+", "", str(user.get("phone") or ""))
            if username:
                values.append(("username", username))
            if email and "@" in email:
                values.append(("email", email))
            if phone and _PHONE_PATTERN.fullmatch(phone):
                values.append(("phone", phone))
            identifiers[str(user["user_id"])] = values

        candidates: dict[str, set[str]] = defaultdict(set)
        db = sqlite3.connect(
            self.store.path.resolve().as_uri() + "?mode=ro",
            uri=True,
            timeout=10,
        )
        db.row_factory = sqlite3.Row
        try:
            self._assert_auth_epoch(db)
            for legacy_user_id, values in identifiers.items():
                for provider, normalized in values:
                    rows = db.execute(
                        """
                        SELECT DISTINCT user_id
                        FROM cloud_identities
                        WHERE provider = ?
                          AND normalized_identifier = ?
                          AND revoked_at IS NULL
                        """,
                        (provider, normalized),
                    ).fetchall()
                    candidates[legacy_user_id].update(
                        str(row["user_id"]) for row in rows
                    )
        finally:
            db.close()
        return {
            user_id: sorted(values)
            for user_id, values in candidates.items()
        }

    def _confirmed_links(self, source_scope: str) -> dict[str, str]:
        db = sqlite3.connect(
            self.store.path.resolve().as_uri() + "?mode=ro",
            uri=True,
            timeout=10,
        )
        db.row_factory = sqlite3.Row
        try:
            self._assert_auth_epoch(db)
            rows = db.execute(
                """
                SELECT legacy_user_id, cloud_user_id
                FROM legacy_identity_links
                WHERE source_scope = ? AND status = 'confirmed'
                """,
                (source_scope,),
            ).fetchall()
        finally:
            db.close()
        return {
            str(row["legacy_user_id"]): str(row["cloud_user_id"])
            for row in rows
        }

    def _candidate_links(self, source_scope: str) -> dict[str, list[str]]:
        db = sqlite3.connect(
            self.store.path.resolve().as_uri() + "?mode=ro",
            uri=True,
            timeout=10,
        )
        db.row_factory = sqlite3.Row
        try:
            self._assert_auth_epoch(db)
            rows = db.execute(
                """
                SELECT legacy_user_id, cloud_user_id
                FROM legacy_identity_links
                WHERE source_scope = ? AND status IN ('candidate', 'conflict')
                ORDER BY created_at
                """,
                (source_scope,),
            ).fetchall()
        finally:
            db.close()
        result: dict[str, set[str]] = defaultdict(set)
        for row in rows:
            result[str(row["legacy_user_id"])].add(str(row["cloud_user_id"]))
        return {
            user_id: sorted(user_ids)
            for user_id, user_ids in result.items()
        }

    def scan(self, *, source_scope: str) -> dict[str, Any]:
        scope = self._validate_scope(source_scope)
        users = self._legacy_users()
        references, table_counts, owner_ids = self._business_reference_report()
        identity_candidates = self._cloud_candidates(users)
        explicit_candidates = self._candidate_links(scope)
        confirmed_links = self._confirmed_links(scope)
        legacy_ids = {str(user["user_id"]) for user in users}

        duplicate_fields: dict[str, set[str]] = defaultdict(set)
        for field in ("student_id", "username", "email"):
            counts = Counter(
                str(user.get(field) or "").strip().casefold()
                for user in users
                if str(user.get(field) or "").strip()
            )
            for user in users:
                value = str(user.get(field) or "").strip().casefold()
                if value and counts[value] > 1:
                    duplicate_fields[str(user["user_id"])].add(field)

        accounts = []
        for user in users:
            user_id = str(user["user_id"])
            identity_matches = identity_candidates.get(user_id, [])
            explicit_matches = explicit_candidates.get(user_id, [])
            matched = sorted(set(identity_matches) | set(explicit_matches))
            duplicate = sorted(duplicate_fields.get(user_id, set()))
            confirmed_cloud_user_id = confirmed_links.get(user_id)
            if confirmed_cloud_user_id is not None:
                status = "confirmed"
            elif duplicate:
                status = "conflict"
            elif explicit_matches:
                status = "candidate"
            elif len(identity_matches) == 1:
                status = "possible_match"
            elif len(identity_matches) > 1:
                status = "conflict"
            else:
                status = "unmapped"
            accounts.append(
                {
                    "legacy_user_id": user_id,
                    "student_id": user.get("student_id"),
                    "username": user.get("username"),
                    "email": user.get("email"),
                    "phone": user.get("phone"),
                    "display_name": user.get("display_name"),
                    "candidate_cloud_user_ids": matched,
                    "identity_candidates": identity_matches,
                    "explicit_candidates": explicit_matches,
                    "confirmed_cloud_user_id": confirmed_cloud_user_id,
                    "duplicate_identifiers": duplicate,
                    "mapping_status": status,
                    "business_reference_count": sum(
                        references.get(user_id, {}).values()
                    ),
                    "business_references": references.get(user_id, {}),
                }
            )

        unmatched = sorted(
            owner
            for owner in owner_ids
            if owner not in legacy_ids
        )
        return {
            "source_scope": scope,
            "generated_at": _stamp(),
            "legacy_account_count": len(accounts),
            "accounts": accounts,
            "business_tables": table_counts,
            "unmatched_owner_ids": unmatched,
            "mapping_policy": {
                "automatic_confirm": False,
                "email_or_phone_alone_is_proof": False,
                "requires_legacy_password_and_one_time_code": True,
            },
        }

    def _legacy_password_record(self, legacy_user_id: str) -> dict[str, Any]:
        db = _readonly_connection(self.settings.auth_db_path)
        try:
            columns = _table_columns(db, "local_users")
            if not {"user_id", "password_salt", "password_hash"} <= columns:
                raise LegacyMigrationError(
                    "旧账号密码 Schema 不受支持",
                    code="legacy_password_schema_invalid",
                    status_code=422,
                )
            def selected(name: str) -> str:
                return f'"{name}"' if name in columns else "NULL"

            row = db.execute(
                "SELECT "
                f'{selected("user_id")} AS user_id, '
                f'{selected("student_id")} AS student_id, '
                f'{selected("username")} AS username, '
                f'{selected("password_salt")} AS password_salt, '
                f'{selected("password_hash")} AS password_hash '
                "FROM local_users WHERE user_id = ?",
                (legacy_user_id,),
            ).fetchone()
        finally:
            db.close()
        if row is None:
            raise LegacyMigrationError(
                "旧账号不存在",
                code="legacy_account_not_found",
                status_code=404,
            )
        return dict(row)

    def _verify_legacy_password(self, record: dict[str, Any], password: str) -> bool:
        try:
            digest = hashlib.pbkdf2_hmac(
                "sha256",
                password.encode("utf-8"),
                bytes.fromhex(str(record["password_salt"])),
                120_000,
            ).hex()
        except (TypeError, ValueError):
            return False
        return hmac.compare_digest(digest, str(record["password_hash"]))

    def _generate_code(self) -> str:
        raw = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))
        return f"{raw[:4]}-{raw[4:]}"

    def issue_migration_code(
        self,
        *,
        source_scope: str,
        legacy_user_id: str,
        cloud_user_id: str,
        device_id: str,
    ) -> dict[str, str]:
        scope = self._validate_scope(source_scope)
        legacy_record = self._legacy_password_record(legacy_user_id)
        now = _now()
        code = self._generate_code()
        db = sqlite3.connect(
            self.store.path,
            timeout=10,
            isolation_level=None,
        )
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA busy_timeout = 10000")
            db.execute("BEGIN IMMEDIATE")
            self._assert_auth_epoch(db)
            user = db.execute(
                "SELECT user_id, status FROM cloud_users WHERE user_id = ?",
                (cloud_user_id,),
            ).fetchone()
            if user is None or user["status"] != "active":
                raise LegacyMigrationError(
                    "目标 Cloud 账号不可用",
                    code="legacy_cloud_account_unavailable",
                    status_code=409,
                )
            confirmed = db.execute(
                """
                SELECT cloud_user_id FROM legacy_identity_links
                WHERE source_scope = ? AND legacy_user_id = ? AND status = 'confirmed'
                """,
                (scope, legacy_user_id),
            ).fetchone()
            if confirmed is not None:
                raise LegacyMigrationError(
                    "该旧账号已经确认绑定",
                    code="legacy_account_already_confirmed",
                    status_code=409,
                )
            db.execute(
                """
                INSERT OR IGNORE INTO legacy_identity_links(
                    link_id, source_scope, legacy_user_id, legacy_student_id,
                    legacy_username, cloud_user_id, status, proof_method,
                    proof_hash, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'candidate', '', '', ?)
                """,
                (
                    f"link_{uuid.uuid4().hex}",
                    scope,
                    legacy_user_id,
                    legacy_record.get("student_id"),
                    legacy_record.get("username"),
                    cloud_user_id,
                    _stamp(now),
                ),
            )
            db.execute(
                """
                UPDATE legacy_migration_codes
                SET status = 'revoked'
                WHERE source_scope = ? AND legacy_user_id = ? AND status = 'active'
                """,
                (scope, legacy_user_id),
            )
            expires_at = _stamp(
                now
                + timedelta(
                    minutes=max(1, self.settings.cloud_auth_legacy_code_ttl_minutes)
                )
            )
            db.execute(
                """
                INSERT INTO legacy_migration_codes(
                    code_id, source_scope, legacy_user_id, cloud_user_id,
                    device_id, code_hash, status, attempt_count,
                    expires_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'active', 0, ?, ?)
                """,
                (
                    f"lmc_{uuid.uuid4().hex}",
                    scope,
                    legacy_user_id,
                    cloud_user_id,
                    device_id[:120],
                    self.code_hasher.hash(code.replace("-", "")),
                    expires_at,
                    _stamp(now),
                ),
            )
            db.execute("COMMIT")
            return {
                "migration_code": code,
                "source_scope": scope,
                "legacy_user_id": legacy_user_id,
                "expires_at": expires_at,
            }
        except Exception:
            try:
                db.rollback()
            except sqlite3.DatabaseError:
                pass
            raise
        finally:
            db.close()

    def confirm_legacy_account(
        self,
        *,
        source_scope: str,
        legacy_user_id: str,
        cloud_user_id: str,
        migration_code: str,
        legacy_password: str,
        device_id: str,
    ) -> dict[str, Any]:
        scope = self._validate_scope(source_scope)
        normalized_code = migration_code.strip().upper().replace(" ", "").replace("-", "")
        legacy_record = self._legacy_password_record(legacy_user_id)
        now = _now()
        db = sqlite3.connect(
            self.store.path,
            timeout=10,
            isolation_level=None,
        )
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA busy_timeout = 10000")
            db.execute("BEGIN IMMEDIATE")
            self._assert_auth_epoch(db)
            code_row = db.execute(
                """
                SELECT * FROM legacy_migration_codes
                WHERE source_scope = ? AND legacy_user_id = ? AND status = 'active'
                ORDER BY created_at DESC LIMIT 1
                """,
                (scope, legacy_user_id),
            ).fetchone()
            if (
                code_row is None
                or code_row["cloud_user_id"] != cloud_user_id
            ):
                raise LegacyMigrationError(
                    "迁移码无效或已被使用",
                    code="legacy_migration_code_invalid",
                    status_code=400,
                )
            if datetime.fromisoformat(code_row["expires_at"]) <= now:
                db.execute(
                    "UPDATE legacy_migration_codes SET status = 'expired' WHERE code_id = ?",
                    (code_row["code_id"],),
                )
                db.commit()
                raise LegacyMigrationError(
                    "迁移码已过期",
                    code="legacy_migration_code_expired",
                    status_code=400,
                )
            if int(code_row["attempt_count"]) >= self.settings.cloud_auth_legacy_code_max_attempts:
                raise LegacyMigrationError(
                    "迁移码尝试次数过多",
                    code="legacy_migration_attempts_exceeded",
                    status_code=429,
                )
            code_valid = True
            try:
                self.code_hasher.verify(code_row["code_hash"], normalized_code)
            except (VerificationError, InvalidHashError):
                code_valid = False
            password_valid = self._verify_legacy_password(
                legacy_record,
                legacy_password,
            )
            if not code_valid or not password_valid:
                attempts = int(code_row["attempt_count"]) + 1
                db.execute(
                    "UPDATE legacy_migration_codes SET attempt_count = ? WHERE code_id = ?",
                    (attempts, code_row["code_id"]),
                )
                db.commit()
                raise LegacyMigrationError(
                    "迁移码或旧账号密码不正确",
                    code="legacy_migration_proof_invalid",
                    status_code=400,
                )

            confirmed = db.execute(
                """
                SELECT * FROM legacy_identity_links
                WHERE source_scope = ? AND legacy_user_id = ? AND status = 'confirmed'
                """,
                (scope, legacy_user_id),
            ).fetchone()
            if confirmed is not None and confirmed["cloud_user_id"] != cloud_user_id:
                db.execute(
                    "UPDATE legacy_migration_codes SET status = 'consumed', consumed_at = ? "
                    "WHERE code_id = ?",
                    (_stamp(now), code_row["code_id"]),
                )
                db.commit()
                raise LegacyMigrationError(
                    "该旧账号已经确认绑定",
                    code="legacy_account_already_confirmed",
                    status_code=409,
                )

            db.execute(
                """
                INSERT INTO legacy_identity_links(
                    link_id, source_scope, legacy_user_id, legacy_student_id,
                    legacy_username, cloud_user_id, status, proof_method,
                    proof_hash, created_at, confirmed_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'confirmed',
                          'legacy_password+migration_code', ?, ?, ?)
                ON CONFLICT(source_scope, legacy_user_id, cloud_user_id)
                DO UPDATE SET
                    status = 'confirmed',
                    proof_method = excluded.proof_method,
                    proof_hash = excluded.proof_hash,
                    confirmed_at = excluded.confirmed_at
                """,
                (
                    f"link_{uuid.uuid4().hex}",
                    scope,
                    legacy_user_id,
                    legacy_record.get("student_id"),
                    legacy_record.get("username"),
                    cloud_user_id,
                    code_row["code_hash"],
                    _stamp(now),
                    _stamp(now),
                ),
            )
            db.execute(
                """
                UPDATE legacy_migration_codes
                SET status = 'consumed', consumed_at = ?
                WHERE code_id = ? AND status = 'active'
                """,
                (_stamp(now), code_row["code_id"]),
            )
            db.execute(
                """
                INSERT INTO login_logs(
                    event_id, user_id, device_id, event_type, result,
                    detail_json, created_at
                ) VALUES (?, ?, ?, 'legacy_migration_claim',
                          'confirmed', ?, ?)
                """,
                (
                    f"log_{uuid.uuid4().hex}",
                    cloud_user_id,
                    device_id[:120],
                    '{"source":"local-migration"}',
                    _stamp(now),
                ),
            )
            db.commit()
            return {
                "status": "confirmed",
                "source_scope": scope,
                "legacy_user_id": legacy_user_id,
                "cloud_user_id": cloud_user_id,
            }
        except Exception:
            if db.in_transaction:
                try:
                    db.rollback()
                except sqlite3.DatabaseError:
                    pass
            raise
        finally:
            db.close()
