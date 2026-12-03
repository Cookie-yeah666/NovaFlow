from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

from app.auth.cloud_store import CloudAuthStore
from app.auth.control import AuthControlError, AuthControlStore
from app.auth.verification import VerificationDeliveryUnavailable, VerificationSender
from app.config import Settings
from app.core.exceptions import CampusAgentError


_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_PATTERN = re.compile(r"^\+?[0-9][0-9 -]{5,19}$")
_USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,32}$")
_INVITE_RAW_PATTERN = re.compile(r"^[A-HJ-NP-Z2-9]{10}$")
_INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


class CloudAuthError(CampusAgentError):
    code = "cloud_auth_error"
    status_code = 400
    message = "身份服务请求失败"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(value: datetime | None = None) -> str:
    return (value or _now()).isoformat(timespec="seconds")


def _hash_token(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _hash_identifier(channel: str, identifier: str) -> str:
    return hashlib.sha256(f"{channel}:{identifier}".encode("utf-8")).hexdigest()


def _hash_context(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest() if value else ""


def _normalize_identifier(channel: str, identifier: str) -> str:
    value = identifier.strip()
    if channel == "email":
        value = value.casefold()
        if not _EMAIL_PATTERN.fullmatch(value):
            raise CloudAuthError(
                "邮箱格式不正确",
                code="invalid_email",
                status_code=422,
            )
    elif channel == "phone":
        value = re.sub(r"[\s-]+", "", value)
        if not _PHONE_PATTERN.fullmatch(value):
            raise CloudAuthError(
                "手机号格式不正确",
                code="invalid_phone",
                status_code=422,
            )
    else:
        raise CloudAuthError(
            "不支持的验证渠道",
            code="unsupported_verification_channel",
            status_code=422,
        )
    return value


def _normalize_invite_code(code: str) -> str:
    raw = re.sub(r"[\s-]+", "", code).upper()
    if len(raw) != 10 or not raw.startswith("SF"):
        raise CloudAuthError(
            "邀请码无效",
            code="invite_code_malformed",
            status_code=422,
        )
    if not _INVITE_RAW_PATTERN.fullmatch(raw):
        raise CloudAuthError(
            "邀请码无效",
            code="invite_code_malformed",
            status_code=422,
        )
    return f"{raw[:2]}-{raw[2:6]}-{raw[6:]}"


def _new_invite_code() -> str:
    raw = "SF" + "".join(secrets.choice(_INVITE_ALPHABET) for _ in range(8))
    return f"{raw[:2]}-{raw[2:6]}-{raw[6:]}"


class CloudAuthService:
    def __init__(
        self,
        settings: Settings,
        store: CloudAuthStore,
        verification_sender: VerificationSender,
        auth_control: AuthControlStore | None = None,
    ) -> None:
        self.settings = settings
        self.store = store
        self.verification_sender = verification_sender
        self.auth_control = auth_control or AuthControlStore(
            settings.cloud_auth_control_db_path,
            data_dir=settings.data_dir,
        )
        self.passwords = PasswordHasher(
            time_cost=2,
            memory_cost=19_456,
            parallelism=1,
            hash_len=32,
            salt_len=16,
            type=Type.ID,
        )
        self._dummy_password_hash = self.passwords.hash("not-a-real-password")
        self._control_error: str | None = None
        self._initialize_auth_control()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.store.path, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def _initialize_auth_control(self) -> None:
        try:
            self.auth_control.initialize()
            current_epoch, current_authority = self.auth_control.current_identity()
            db = self._connect()
            try:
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
                        "UPDATE cloud_sessions SET revoked_at = COALESCE(revoked_at, ?), "
                        "revoke_reason = CASE WHEN revoked_at IS NULL THEN 'epoch_upgrade' "
                        "ELSE revoke_reason END",
                        (_stamp(),),
                    )
                    db.execute(
                        "UPDATE cloud_refresh_tokens SET revoked_at = COALESCE(revoked_at, ?)",
                        (_stamp(),),
                    )
                    db.execute(
                        """
                        INSERT INTO cloud_auth_meta(meta_key, meta_value, updated_at)
                        VALUES ('auth_epoch', ?, ?)
                        ON CONFLICT(meta_key) DO UPDATE SET
                            meta_value = excluded.meta_value,
                            updated_at = excluded.updated_at
                        """,
                        (str(current_epoch), _stamp()),
                    )
                    db.execute(
                        """
                        INSERT INTO cloud_auth_meta(meta_key, meta_value, updated_at)
                        VALUES ('auth_authority_id', ?, ?)
                        ON CONFLICT(meta_key) DO UPDATE SET
                            meta_value = excluded.meta_value,
                            updated_at = excluded.updated_at
                        """,
                        (current_authority, _stamp()),
                    )
                elif stored_epoch != current_epoch or stored_authority != current_authority:
                    raise AuthControlError("云认证数据库与 AuthControl Epoch 不一致")
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()
        except (AuthControlError, OSError, sqlite3.DatabaseError) as exc:
            self._control_error = str(exc)

    def _current_epoch(self, db: sqlite3.Connection | None = None) -> int:
        if self._control_error is not None:
            raise CloudAuthError(
                "认证安全状态不可用",
                code="auth_control_unavailable",
                status_code=503,
            )
        try:
            current, current_authority = self.auth_control.current_identity()
        except (AuthControlError, OSError, sqlite3.DatabaseError) as exc:
            self._control_error = str(exc)
            raise CloudAuthError(
                "认证安全状态不可用",
                code="auth_control_unavailable",
                status_code=503,
            ) from exc
        owns_connection = db is None
        connection = db or self._connect()
        try:
            rows = connection.execute(
                "SELECT meta_key, meta_value FROM cloud_auth_meta "
                "WHERE meta_key IN ('auth_epoch', 'auth_authority_id')"
            ).fetchall()
            metadata = {row["meta_key"]: row["meta_value"] for row in rows}
        finally:
            if owns_connection:
                connection.close()
        if (
            int(metadata.get("auth_epoch", "0")) != current
            or str(metadata.get("auth_authority_id", "")) != current_authority
        ):
            self._control_error = "cloud_auth.db epoch mismatch"
            raise CloudAuthError(
                "数据库恢复后认证尚未完成安全复位",
                code="auth_restore_required",
                status_code=503,
            )
        return current

    @staticmethod
    def _public_user(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        data = dict(row)
        return {
            "user_id": data["user_id"],
            "status": data["status"],
            "display_name": data["display_name"],
            "school_code": data["school_code"],
            "student_id": data["student_id"],
            "created_at": data["created_at"],
            "updated_at": data["updated_at"],
        }

    @staticmethod
    def _log_event(
        db: sqlite3.Connection,
        *,
        event_type: str,
        result: str,
        user_id: str | None = None,
        session_id: str | None = None,
        device_id: str | None = None,
        ip_address: str = "",
        user_agent: str = "",
        detail: dict[str, Any] | None = None,
    ) -> None:
        db.execute(
            """
            INSERT INTO login_logs(
                event_id, user_id, session_id, device_id, event_type, result,
                ip_hash, user_agent_hash, detail_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"log_{uuid.uuid4().hex}",
                user_id,
                session_id,
                device_id,
                event_type,
                result,
                _hash_context(ip_address),
                _hash_context(user_agent),
                json.dumps(detail or {}, ensure_ascii=False, separators=(",", ":")),
                _stamp(),
            ),
        )

    def _new_session(
        self,
        db: sqlite3.Connection,
        *,
        user: sqlite3.Row | dict[str, Any],
        device_name: str,
        platform: str,
    ) -> dict[str, Any]:
        user_id = str(user["user_id"] if isinstance(user, sqlite3.Row) else user["user_id"])
        now = _now()
        auth_epoch = self._current_epoch(db)
        session_id = f"sess_{uuid.uuid4().hex}"
        device_id = f"dev_{uuid.uuid4().hex}"
        access_token = secrets.token_urlsafe(32)
        refresh_token = secrets.token_urlsafe(48)
        csrf_token = secrets.token_urlsafe(32)
        refresh_id = f"rt_{uuid.uuid4().hex}"
        access_expires = now + timedelta(
            minutes=max(1, self.settings.cloud_auth_access_token_minutes)
        )
        refresh_expires = now + timedelta(
            days=max(1, self.settings.cloud_auth_refresh_token_days)
        )
        db.execute(
            """
            INSERT INTO cloud_devices(
                device_id, user_id, device_name, platform,
                first_seen_at, last_seen_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(device_id, user_id) DO UPDATE SET
                device_name = excluded.device_name,
                platform = excluded.platform,
                last_seen_at = excluded.last_seen_at
            """,
            (
                device_id,
                user_id,
                device_name.strip()[:120] or "Unknown device",
                platform.strip()[:40] or "unknown",
                _stamp(now),
                _stamp(now),
            ),
        )
        db.execute(
            """
            INSERT INTO cloud_sessions(
                session_id, user_id, device_id, access_token_hash,
                csrf_secret_hash, created_at, last_seen_at, expires_at, auth_epoch
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                user_id,
                device_id,
                _hash_token(access_token),
                _hash_token(csrf_token),
                _stamp(now),
                _stamp(now),
                _stamp(access_expires),
                auth_epoch,
            ),
        )
        db.execute(
            """
            INSERT INTO cloud_refresh_tokens(
                refresh_id, session_id, family_id, token_hash,
                issued_at, expires_at, auth_epoch
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                refresh_id,
                session_id,
                f"fam_{uuid.uuid4().hex}",
                _hash_token(refresh_token),
                _stamp(now),
                _stamp(refresh_expires),
                auth_epoch,
            ),
        )
        return {
            "user": self._public_user(user),
            "session_id": session_id,
            "device_id": device_id,
            "access_token": access_token,
            "refresh_token": refresh_token,
            "csrf_token": csrf_token,
            "access_expires_at": _stamp(access_expires),
            "refresh_expires_at": _stamp(refresh_expires),
        }

    def _consume_rate_limit(
        self,
        db: sqlite3.Connection,
        *,
        rate_key: str,
        limit: int,
        window_seconds: int,
        error_code: str,
    ) -> None:
        if limit <= 0:
            return
        now = int(time.time())
        window_start = now - (now % max(1, window_seconds))
        expires_at = window_start + max(1, window_seconds)
        row = db.execute(
            "SELECT * FROM auth_rate_limits WHERE rate_key = ?",
            (rate_key,),
        ).fetchone()
        if row is None or int(row["window_start"]) != window_start:
            db.execute(
                """
                INSERT INTO auth_rate_limits(
                    rate_key, window_start, attempt_count, expires_at, updated_at
                ) VALUES (?, ?, 1, ?, ?)
                ON CONFLICT(rate_key) DO UPDATE SET
                    window_start = excluded.window_start,
                    attempt_count = 1,
                    expires_at = excluded.expires_at,
                    updated_at = excluded.updated_at
                """,
                (rate_key, window_start, expires_at, _stamp()),
            )
            return
        if int(row["attempt_count"]) >= limit:
            raise CloudAuthError(
                "请求过于频繁，请稍后再试",
                code=error_code,
                status_code=429,
            )
        db.execute(
            """
            UPDATE auth_rate_limits
            SET attempt_count = attempt_count + 1, updated_at = ?
            WHERE rate_key = ?
            """,
            (_stamp(), rate_key),
        )

    def _consume_verification_rate_limits(
        self,
        db: sqlite3.Connection,
        *,
        channel: str,
        normalized_identifier: str,
        ip_address: str,
    ) -> None:
        identifier_key = _hash_identifier(channel, normalized_identifier)
        self._consume_rate_limit(
            db,
            rate_key=f"code:identifier:hour:{identifier_key}",
            limit=self.settings.cloud_auth_code_identifier_hourly_limit,
            window_seconds=3600,
            error_code="verification_request_too_frequent",
        )
        self._consume_rate_limit(
            db,
            rate_key=f"code:identifier:day:{identifier_key}",
            limit=self.settings.cloud_auth_code_identifier_daily_limit,
            window_seconds=86400,
            error_code="verification_daily_limit_reached",
        )
        if ip_address:
            ip_key = _hash_context(ip_address)
            self._consume_rate_limit(
                db,
                rate_key=f"code:ip:hour:{ip_key}",
                limit=self.settings.cloud_auth_code_ip_hourly_limit,
                window_seconds=3600,
                error_code="verification_ip_limit_reached",
            )
            self._consume_rate_limit(
                db,
                rate_key=f"code:ip:day:{ip_key}",
                limit=self.settings.cloud_auth_code_ip_daily_limit,
                window_seconds=86400,
                error_code="verification_ip_daily_limit_reached",
            )
        self._consume_rate_limit(
            db,
            rate_key="code:global:hour",
            limit=self.settings.cloud_auth_code_global_hourly_limit,
            window_seconds=3600,
            error_code="verification_global_limit_reached",
        )

    def _identity_user(
        self,
        db: sqlite3.Connection,
        *,
        provider: str,
        normalized_identifier: str,
    ) -> sqlite3.Row | None:
        return db.execute(
            """
            SELECT u.*
            FROM cloud_identities i
            JOIN cloud_users u ON u.user_id = i.user_id
            WHERE i.provider = ?
              AND i.normalized_identifier = ?
              AND i.revoked_at IS NULL
            """,
            (provider, normalized_identifier),
        ).fetchone()

    @staticmethod
    def _public_invite(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        data = dict(row)
        return {
            "invite_id": data["invite_id"],
            "label": data["label"],
            "code_hint": data["code_hint"],
            "status": data["status"],
            "note": data["note"],
            "created_at": data["created_at"],
            "updated_at": data["updated_at"],
            "claimed_at": data["claimed_at"],
            "claimed_by_user_id": data["claimed_by_user_id"],
        }

    def issue_invite_codes(
        self,
        *,
        count: int,
        prefix: str = "BETA",
    ) -> list[dict[str, Any]]:
        if count < 1 or count > 100:
            raise CloudAuthError(
                "邀请码数量必须在 1 到 100 之间",
                code="invalid_invite_count",
                status_code=422,
            )
        clean_prefix = re.sub(r"[^A-Za-z0-9_-]+", "", prefix).strip("-_").upper()
        if not clean_prefix or len(clean_prefix) > 16:
            raise CloudAuthError(
                "邀请码批次名称无效",
                code="invalid_invite_prefix",
                status_code=422,
            )
        db = self._connect()
        created: list[dict[str, Any]] = []
        try:
            db.execute("BEGIN IMMEDIATE")
            max_label = db.execute(
                "SELECT label FROM cloud_invite_codes "
                "WHERE label LIKE ? ORDER BY label DESC LIMIT 1",
                (f"{clean_prefix}-%",),
            ).fetchone()
            start = 1
            if max_label is not None:
                try:
                    start = int(str(max_label["label"]).rsplit("-", 1)[1]) + 1
                except (IndexError, ValueError):
                    start = 1
            for offset in range(count):
                label = f"{clean_prefix}-{start + offset:02d}"
                for _attempt in range(10):
                    code = _new_invite_code()
                    try:
                        invite_id = f"inv_{uuid.uuid4().hex}"
                        now = _stamp()
                        db.execute(
                            """
                            INSERT INTO cloud_invite_codes(
                                invite_id, label, code_hash, code_hint, status,
                                note, created_at, updated_at
                            ) VALUES (?, ?, ?, ?, 'active', '', ?, ?)
                            """,
                            (
                                invite_id,
                                label,
                                _hash_token(code),
                                code[-4:],
                                now,
                                now,
                            ),
                        )
                    except sqlite3.IntegrityError:
                        continue
                    created.append(
                        {
                            "invite_id": invite_id,
                            "label": label,
                            "code": code,
                            "code_hint": code[-4:],
                            "status": "active",
                        }
                    )
                    break
                else:
                    raise CloudAuthError(
                        "邀请码生成失败，请重试",
                        code="invite_generation_failed",
                        status_code=500,
                    )
            db.execute("COMMIT")
            return created
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def list_invite_codes(self) -> list[dict[str, Any]]:
        db = self._connect()
        try:
            rows = db.execute(
                "SELECT * FROM cloud_invite_codes ORDER BY created_at, label"
            ).fetchall()
            return [self._public_invite(row) for row in rows]
        finally:
            db.close()

    def has_active_invite_codes(self) -> bool:
        if not self.settings.cloud_auth_invite_enabled:
            return False
        db = self._connect()
        try:
            row = db.execute(
                "SELECT 1 FROM cloud_invite_codes "
                "WHERE status = 'active' LIMIT 1"
            ).fetchone()
            return row is not None
        finally:
            db.close()

    def replace_invite_code(self, invite_id: str) -> dict[str, Any]:
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM cloud_invite_codes WHERE invite_id = ?",
                (invite_id,),
            ).fetchone()
            if row is None:
                raise CloudAuthError(
                    "邀请码不存在",
                    code="invite_code_not_found",
                    status_code=404,
                )
            if row["status"] == "claimed":
                raise CloudAuthError(
                    "已使用的邀请码不能替换",
                    code="invite_code_claimed",
                    status_code=409,
                )
            for _attempt in range(10):
                code = _new_invite_code()
                try:
                    db.execute(
                        """
                        UPDATE cloud_invite_codes
                        SET code_hash = ?, code_hint = ?, status = 'active',
                            updated_at = ?
                        WHERE invite_id = ?
                        """,
                        (_hash_token(code), code[-4:], _stamp(), invite_id),
                    )
                except sqlite3.IntegrityError:
                    continue
                break
            else:
                raise CloudAuthError(
                    "邀请码生成失败，请重试",
                    code="invite_generation_failed",
                    status_code=500,
                )
            db.execute("COMMIT")
            return {
                "invite_id": invite_id,
                "label": row["label"],
                "code": code,
                "code_hint": code[-4:],
                "status": "active",
            }
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def set_invite_code_status(
        self,
        invite_id: str,
        status: str,
    ) -> dict[str, Any]:
        if status not in {"active", "disabled"}:
            raise CloudAuthError(
                "邀请码状态无效",
                code="invalid_invite_status",
                status_code=422,
            )
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM cloud_invite_codes WHERE invite_id = ?",
                (invite_id,),
            ).fetchone()
            if row is None:
                raise CloudAuthError(
                    "邀请码不存在",
                    code="invite_code_not_found",
                    status_code=404,
                )
            if row["status"] == "claimed":
                raise CloudAuthError(
                    "已使用的邀请码不能修改状态",
                    code="invite_code_claimed",
                    status_code=409,
                )
            db.execute(
                "UPDATE cloud_invite_codes SET status = ?, updated_at = ? "
                "WHERE invite_id = ?",
                (status, _stamp(), invite_id),
            )
            db.execute("COMMIT")
            return {
                **self._public_invite(row),
                "status": status,
                "updated_at": _stamp(),
            }
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _create_registration_record(
        self,
        db: sqlite3.Connection,
        *,
        channel: str,
        normalized_identifier: str,
        password: str,
        display_name: str,
        username: str | None,
        school_code: str,
        student_id: str | None,
        device_name: str,
        platform: str,
        identity_verified_at: str | None,
        ip_address: str,
        user_agent: str,
        registration_source: str,
    ) -> dict[str, Any]:
        normalized_username = username.strip().casefold() if username else ""
        if normalized_username and not _USERNAME_PATTERN.fullmatch(normalized_username):
            raise CloudAuthError(
                "用户名必须为 3 到 32 位字母、数字或下划线",
                code="invalid_username",
                status_code=422,
            )
        clean_display_name = (
            display_name.strip()[:60]
            or normalized_identifier.split("@")[0][:60]
            or "体验同学"
        )
        if self._identity_user(
            db,
            provider=channel,
            normalized_identifier=normalized_identifier,
        ):
            raise CloudAuthError(
                "该账号已经注册",
                code="identity_already_registered",
                status_code=409,
            )
        if normalized_username and self._identity_user(
            db,
            provider="username",
            normalized_identifier=normalized_username,
        ):
            raise CloudAuthError(
                "用户名已被使用",
                code="username_taken",
                status_code=409,
            )
        now = _now()
        user_id = f"usr_{uuid.uuid4().hex}"
        db.execute(
            """
            INSERT INTO cloud_users(
                user_id, status, display_name, school_code, student_id,
                created_at, updated_at
            ) VALUES (?, 'active', ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                clean_display_name,
                school_code.strip()[:40],
                student_id.strip()[:64] if student_id else None,
                _stamp(now),
                _stamp(now),
            ),
        )
        db.execute(
            """
            INSERT INTO cloud_credentials(
                user_id, password_hash, algorithm, password_version,
                failed_attempts, password_changed_at
            ) VALUES (?, ?, 'argon2id', 1, 0, ?)
            """,
            (user_id, self.passwords.hash(password), _stamp(now)),
        )
        db.execute(
            """
            INSERT INTO cloud_identities(
                identity_id, user_id, provider, subject,
                normalized_identifier, verified_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"id_{uuid.uuid4().hex}",
                user_id,
                channel,
                normalized_identifier,
                normalized_identifier,
                identity_verified_at,
                _stamp(now),
            ),
        )
        if normalized_username:
            db.execute(
                """
                INSERT INTO cloud_identities(
                    identity_id, user_id, provider, subject,
                    normalized_identifier, verified_at, created_at
                ) VALUES (?, ?, 'username', ?, ?, ?, ?)
                """,
                (
                    f"id_{uuid.uuid4().hex}",
                    user_id,
                    normalized_username,
                    normalized_username,
                    _stamp(now),
                    _stamp(now),
                ),
            )
        user = db.execute(
            "SELECT * FROM cloud_users WHERE user_id = ?", (user_id,)
        ).fetchone()
        result = self._new_session(
            db,
            user=user,
            device_name=device_name,
            platform=platform,
        )
        self._log_event(
            db,
            event_type="register",
            result="success",
            user_id=user_id,
            session_id=result["session_id"],
            device_id=result["device_id"],
            ip_address=ip_address,
            user_agent=user_agent,
            detail={"source": registration_source},
        )
        return result

    def confirm_invite_registration(
        self,
        *,
        invite_code: str,
        email: str,
        password: str,
        display_name: str,
        username: str | None,
        school_code: str = "",
        student_id: str | None = None,
        device_name: str,
        platform: str,
        ip_address: str = "",
        user_agent: str = "",
    ) -> dict[str, Any]:
        if not self.settings.cloud_auth_invite_enabled:
            raise CloudAuthError(
                "邀请码注册暂未开放",
                code="invite_registration_disabled",
                status_code=503,
            )
        normalized_code = _normalize_invite_code(invite_code)
        normalized_email = _normalize_identifier("email", email)
        if len(password) < 8 or len(password) > 256:
            raise CloudAuthError(
                "密码长度必须为 8 到 256 个字符",
                code="password_policy_failed",
                status_code=422,
            )
        db = self._connect()
        claim_started = False
        try:
            db.execute("BEGIN IMMEDIATE")
            if ip_address:
                self._consume_rate_limit(
                    db,
                    rate_key=f"invite:ip:hour:{_hash_context(ip_address)}",
                    limit=20,
                    window_seconds=3600,
                    error_code="invite_rate_limited",
                )
            row = db.execute(
                "SELECT * FROM cloud_invite_codes WHERE code_hash = ?",
                (_hash_token(normalized_code),),
            ).fetchone()
            if row is None:
                raise CloudAuthError(
                    "邀请码无效",
                    code="invite_code_invalid",
                    status_code=400,
                )
            if row["status"] == "claimed":
                raise CloudAuthError(
                    "邀请码已被使用",
                    code="invite_code_used",
                    status_code=409,
                )
            if row["status"] != "active":
                raise CloudAuthError(
                    "邀请码已停用",
                    code="invite_code_disabled",
                    status_code=403,
                )
            claim_started = True
            result = self._create_registration_record(
                db,
                channel="email",
                normalized_identifier=normalized_email,
                password=password,
                display_name=display_name,
                username=username,
                school_code=school_code,
                student_id=student_id,
                device_name=device_name,
                platform=platform,
                identity_verified_at=None,
                ip_address=ip_address,
                user_agent=user_agent,
                registration_source="invite",
            )
            now = _stamp()
            claimed = db.execute(
                """
                UPDATE cloud_invite_codes
                SET status = 'claimed', claimed_at = ?, claimed_by_user_id = ?,
                    updated_at = ?
                WHERE invite_id = ? AND status = 'active'
                """,
                (now, result["user"]["user_id"], now, row["invite_id"]),
            )
            if claimed.rowcount != 1:
                raise CloudAuthError(
                    "邀请码已被使用",
                    code="invite_code_used",
                    status_code=409,
                )
            db.execute("COMMIT")
            return result
        except Exception:
            try:
                db.execute("ROLLBACK" if claim_started else "COMMIT")
            except sqlite3.DatabaseError:
                pass
            raise
        finally:
            db.close()

    def request_registration_code(
        self,
        *,
        channel: str,
        identifier: str,
        ip_address: str = "",
    ) -> None:
        normalized = _normalize_identifier(channel, identifier)
        now = _now()
        identifier_hash = _hash_identifier(channel, normalized)
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            if self._identity_user(
                db,
                provider=channel,
                normalized_identifier=normalized,
            ):
                db.execute("COMMIT")
                return
            latest = db.execute(
                """
                SELECT created_at
                FROM verification_codes
                WHERE purpose = 'register'
                  AND channel = ?
                  AND identifier_hash = ?
                  AND consumed_at IS NULL
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (channel, identifier_hash),
            ).fetchone()
            if latest is not None:
                created = datetime.fromisoformat(latest["created_at"])
                elapsed = (now - created).total_seconds()
                if elapsed < self.settings.cloud_auth_code_cooldown_seconds:
                    raise CloudAuthError(
                        "验证码发送过于频繁，请稍后再试",
                        code="verification_request_too_frequent",
                        status_code=429,
                    )
            self._consume_verification_rate_limits(
                db,
                channel=channel,
                normalized_identifier=normalized,
                ip_address=ip_address,
            )
            code = f"{secrets.randbelow(1_000_000):06d}"
            db.execute(
                """
                INSERT INTO verification_codes(
                    code_id, purpose, channel, identifier_hash, code_hash,
                    attempt_count, expires_at, created_at
                ) VALUES (?, 'register', ?, ?, ?, 0, ?, ?)
                """,
                (
                    f"code_{uuid.uuid4().hex}",
                    channel,
                    identifier_hash,
                    self.passwords.hash(code),
                    _stamp(
                        now
                        + timedelta(
                            minutes=max(1, self.settings.cloud_auth_code_ttl_minutes)
                        )
                    ),
                    _stamp(now),
                ),
            )
            db.execute("COMMIT")
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
        try:
            self.verification_sender.send(
                channel=channel,
                identifier=normalized,
                code=code,
                purpose="register",
            )
        except VerificationDeliveryUnavailable as exc:
            cleanup = self._connect()
            try:
                cleanup.execute(
                    "UPDATE verification_codes SET consumed_at = ? "
                    "WHERE purpose = 'register' AND channel = ? "
                    "AND identifier_hash = ? AND consumed_at IS NULL",
                    (_stamp(), channel, identifier_hash),
                )
            finally:
                cleanup.close()
            raise CloudAuthError(
                "验证码发送服务尚未配置",
                code=f"{channel}_delivery_not_configured",
                status_code=503,
            ) from exc

    def request_login_code(
        self,
        *,
        channel: str,
        identifier: str,
        ip_address: str = "",
    ) -> None:
        normalized = _normalize_identifier(channel, identifier)
        now = _now()
        identifier_hash = _hash_identifier(channel, normalized)
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            if self._identity_user(
                db,
                provider=channel,
                normalized_identifier=normalized,
            ) is None:
                db.execute("COMMIT")
                return
            latest = db.execute(
                """
                SELECT created_at
                FROM verification_codes
                WHERE purpose = 'login'
                  AND channel = ?
                  AND identifier_hash = ?
                  AND consumed_at IS NULL
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (channel, identifier_hash),
            ).fetchone()
            if latest is not None:
                created = datetime.fromisoformat(latest["created_at"])
                if (
                    now - created
                ).total_seconds() < self.settings.cloud_auth_code_cooldown_seconds:
                    raise CloudAuthError(
                        "验证码发送过于频繁，请稍后再试",
                        code="verification_request_too_frequent",
                        status_code=429,
                    )
            self._consume_verification_rate_limits(
                db,
                channel=channel,
                normalized_identifier=normalized,
                ip_address=ip_address,
            )
            code = f"{secrets.randbelow(1_000_000):06d}"
            db.execute(
                """
                INSERT INTO verification_codes(
                    code_id, purpose, channel, identifier_hash, code_hash,
                    attempt_count, expires_at, created_at
                ) VALUES (?, 'login', ?, ?, ?, 0, ?, ?)
                """,
                (
                    f"code_{uuid.uuid4().hex}",
                    channel,
                    identifier_hash,
                    self.passwords.hash(code),
                    _stamp(
                        now
                        + timedelta(
                            minutes=max(1, self.settings.cloud_auth_code_ttl_minutes)
                        )
                    ),
                    _stamp(now),
                ),
            )
            db.execute("COMMIT")
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
        try:
            self.verification_sender.send(
                channel=channel,
                identifier=normalized,
                code=code,
                purpose="login",
            )
        except VerificationDeliveryUnavailable as exc:
            cleanup = self._connect()
            try:
                cleanup.execute(
                    "UPDATE verification_codes SET consumed_at = ? "
                    "WHERE purpose = 'login' AND channel = ? "
                    "AND identifier_hash = ? AND consumed_at IS NULL",
                    (_stamp(), channel, identifier_hash),
                )
            finally:
                cleanup.close()
            raise CloudAuthError(
                "验证码发送服务尚未配置",
                code=f"{channel}_delivery_not_configured",
                status_code=503,
            ) from exc

    def _consume_code(
        self,
        db: sqlite3.Connection,
        *,
        purpose: str,
        channel: str,
        normalized_identifier: str,
        code: str,
    ) -> None:
        identifier_hash = _hash_identifier(channel, normalized_identifier)
        row = db.execute(
            """
            SELECT *
            FROM verification_codes
            WHERE purpose = ?
              AND channel = ?
              AND identifier_hash = ?
              AND consumed_at IS NULL
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (purpose, channel, identifier_hash),
        ).fetchone()
        if row is None:
            raise CloudAuthError(
                "验证码无效或已过期",
                code="verification_code_invalid",
                status_code=400,
            )
        if datetime.fromisoformat(row["expires_at"]) <= _now():
            raise CloudAuthError(
                "验证码已过期",
                code="verification_code_expired",
                status_code=400,
            )
        if int(row["attempt_count"]) >= self.settings.cloud_auth_code_max_attempts:
            raise CloudAuthError(
                "验证码尝试次数过多",
                code="verification_attempts_exceeded",
                status_code=429,
            )
        try:
            self.passwords.verify(row["code_hash"], code)
        except (VerificationError, InvalidHashError) as exc:
            attempts = int(row["attempt_count"]) + 1
            db.execute(
                "UPDATE verification_codes SET attempt_count = ? WHERE code_id = ?",
                (attempts, row["code_id"]),
            )
            raise CloudAuthError(
                "验证码无效或已过期",
                code="verification_code_invalid",
                status_code=400,
            ) from exc
        db.execute(
            "UPDATE verification_codes SET consumed_at = ? WHERE code_id = ?",
            (_stamp(), row["code_id"]),
        )

    def confirm_registration(
        self,
        *,
        channel: str,
        identifier: str,
        code: str,
        password: str,
        display_name: str,
        username: str | None,
        school_code: str = "",
        student_id: str | None = None,
        device_name: str,
        platform: str,
        ip_address: str = "",
        user_agent: str = "",
    ) -> dict[str, Any]:
        normalized = _normalize_identifier(channel, identifier)
        if len(password) < 8 or len(password) > 256:
            raise CloudAuthError(
                "密码长度必须为 8 到 256 个字符",
                code="password_policy_failed",
                status_code=422,
            )
        db = self._connect()
        code_verified = False
        try:
            db.execute("BEGIN IMMEDIATE")
            self._consume_code(
                db,
                purpose="register",
                channel=channel,
                normalized_identifier=normalized,
                code=code,
            )
            code_verified = True
            result = self._create_registration_record(
                db,
                channel=channel,
                normalized_identifier=normalized,
                password=password,
                display_name=display_name,
                username=username,
                school_code=school_code,
                student_id=student_id,
                device_name=device_name,
                platform=platform,
                identity_verified_at=_stamp(),
                ip_address=ip_address,
                user_agent=user_agent,
                registration_source="verification_code",
            )
            db.execute("COMMIT")
            return result
        except Exception:
            try:
                db.execute("ROLLBACK" if code_verified else "COMMIT")
            except sqlite3.DatabaseError:
                pass
            raise
        finally:
            db.close()

    def confirm_email_registration(self, **kwargs: Any) -> dict[str, Any]:
        email = kwargs.pop("email")
        return self.confirm_registration(
            channel="email",
            identifier=email,
            **kwargs,
        )

    def confirm_phone_registration(self, **kwargs: Any) -> dict[str, Any]:
        phone = kwargs.pop("phone")
        return self.confirm_registration(
            channel="phone",
            identifier=phone,
            **kwargs,
        )

    def login_password(
        self,
        *,
        identifier: str,
        password: str,
        device_name: str,
        platform: str,
        ip_address: str = "",
        user_agent: str = "",
    ) -> dict[str, Any]:
        value = identifier.strip()
        provider = "email" if "@" in value else "username"
        normalized = value.casefold()
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            if ip_address:
                ip_key = _hash_context(ip_address)
                self._consume_rate_limit(
                    db,
                    rate_key=f"login:ip:window:{ip_key}",
                    limit=self.settings.cloud_auth_login_ip_attempt_limit,
                    window_seconds=max(
                        60, self.settings.cloud_auth_login_ip_window_minutes * 60
                    ),
                    error_code="login_rate_limited",
                )
                self._consume_rate_limit(
                    db,
                    rate_key=f"login:ip:day:{ip_key}",
                    limit=self.settings.cloud_auth_login_ip_daily_limit,
                    window_seconds=86400,
                    error_code="login_daily_limit_reached",
                )
            user = self._identity_user(
                db,
                provider=provider,
                normalized_identifier=normalized,
            )
            if user is None:
                try:
                    self.passwords.verify(self._dummy_password_hash, password)
                except VerificationError:
                    pass
                self._log_event(
                    db,
                    event_type="login_password",
                    result="invalid_credentials",
                    ip_address=ip_address,
                    user_agent=user_agent,
                )
                db.execute("COMMIT")
                raise CloudAuthError(
                    "账号或密码不正确",
                    code="invalid_credentials",
                    status_code=401,
                )
            if user["status"] != "active":
                raise CloudAuthError(
                    "账号当前不可登录",
                    code="account_not_active",
                    status_code=403,
                )
            credential = db.execute(
                "SELECT * FROM cloud_credentials WHERE user_id = ?",
                (user["user_id"],),
            ).fetchone()
            if credential is None:
                raise CloudAuthError(
                    "账号或密码不正确",
                    code="invalid_credentials",
                    status_code=401,
                )
            locked_until = credential["locked_until"]
            if locked_until and datetime.fromisoformat(locked_until) > _now():
                raise CloudAuthError(
                    "登录尝试过多，请稍后再试",
                    code="account_locked",
                    status_code=429,
                )
            try:
                verified = self.passwords.verify(credential["password_hash"], password)
            except (VerificationError, InvalidHashError):
                verified = False
            if not verified:
                attempts = int(credential["failed_attempts"]) + 1
                lock_until = None
                if attempts >= self.settings.cloud_auth_login_max_attempts:
                    lock_until = _stamp(
                        _now()
                        + timedelta(
                            minutes=max(1, self.settings.cloud_auth_lockout_minutes)
                        )
                    )
                db.execute(
                    """
                    UPDATE cloud_credentials
                    SET failed_attempts = ?, locked_until = ?
                    WHERE user_id = ?
                    """,
                    (attempts, lock_until, user["user_id"]),
                )
                self._log_event(
                    db,
                    event_type="login_password",
                    result="invalid_credentials",
                    user_id=user["user_id"],
                    ip_address=ip_address,
                    user_agent=user_agent,
                )
                db.execute("COMMIT")
                raise CloudAuthError(
                    "登录尝试过多，请稍后再试" if lock_until else "账号或密码不正确",
                    code="account_locked" if lock_until else "invalid_credentials",
                    status_code=429 if lock_until else 401,
                )
            new_hash = (
                self.passwords.hash(password)
                if self.passwords.check_needs_rehash(credential["password_hash"])
                else credential["password_hash"]
            )
            db.execute(
                """
                UPDATE cloud_credentials
                SET password_hash = ?, failed_attempts = 0, locked_until = NULL
                WHERE user_id = ?
                """,
                (new_hash, user["user_id"]),
            )
            result = self._new_session(
                db,
                user=user,
                device_name=device_name,
                platform=platform,
            )
            self._log_event(
                db,
                event_type="login_password",
                result="success",
                user_id=user["user_id"],
                session_id=result["session_id"],
                device_id=result["device_id"],
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.execute("COMMIT")
            return result
        except Exception:
            if db.in_transaction:
                try:
                    db.execute("ROLLBACK")
                except sqlite3.DatabaseError:
                    pass
            raise
        finally:
            db.close()

    def authenticate_access(self, access_token: str) -> dict[str, Any]:
        if not access_token:
            raise CloudAuthError(
                "需要登录",
                code="cloud_auth_required",
                status_code=401,
            )
        db = self._connect()
        try:
            current_epoch = self._current_epoch(db)
            row = db.execute(
                """
                SELECT u.*, s.session_id, s.device_id, s.csrf_secret_hash,
                       s.last_seen_at, s.expires_at, s.revoked_at,
                       s.auth_epoch
                FROM cloud_sessions s
                JOIN cloud_users u ON u.user_id = s.user_id
                WHERE s.access_token_hash = ?
                """,
                (_hash_token(access_token),),
            ).fetchone()
            if (
                row is None
                or row["revoked_at"] is not None
                or datetime.fromisoformat(row["expires_at"]) <= _now()
                or row["status"] != "active"
                or int(row["auth_epoch"]) != current_epoch
            ):
                raise CloudAuthError(
                    "登录状态已失效",
                    code="cloud_session_invalid",
                    status_code=401,
                )
            last_seen = datetime.fromisoformat(row["last_seen_at"])
            if _now() - last_seen >= timedelta(minutes=5):
                db.execute(
                    "UPDATE cloud_sessions SET last_seen_at = ? WHERE session_id = ?",
                    (_stamp(), row["session_id"]),
                )
            return {
                "user_id": row["user_id"],
                "status": row["status"],
                "display_name": row["display_name"],
                "school_code": row["school_code"],
                "student_id": row["student_id"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "session_id": row["session_id"],
                "device_id": row["device_id"],
            }
        finally:
            db.close()

    def validate_csrf(self, session_id: str, csrf_token: str) -> None:
        if not csrf_token:
            raise CloudAuthError(
                "缺少 CSRF 凭证",
                code="csrf_invalid",
                status_code=403,
            )
        db = self._connect()
        try:
            row = db.execute(
                "SELECT csrf_secret_hash FROM cloud_sessions "
                "WHERE session_id = ? AND revoked_at IS NULL",
                (session_id,),
            ).fetchone()
        finally:
            db.close()
        if row is None or not hmac.compare_digest(
            str(row["csrf_secret_hash"] or ""),
            _hash_token(csrf_token),
        ):
            raise CloudAuthError(
                "CSRF 凭证无效",
                code="csrf_invalid",
                status_code=403,
            )

    def refresh_session(
        self,
        *,
        refresh_token: str,
        csrf_token: str | None = None,
        device_name: str,
        platform: str,
        ip_address: str = "",
        user_agent: str = "",
    ) -> dict[str, Any]:
        del device_name, platform
        if not refresh_token:
            raise CloudAuthError(
                "刷新凭证无效",
                code="refresh_invalid",
                status_code=401,
            )
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            current_epoch = self._current_epoch(db)
            row = db.execute(
                """
                SELECT r.*, s.user_id, s.device_id, s.revoked_at AS session_revoked_at,
                       s.csrf_secret_hash, s.auth_epoch AS session_auth_epoch,
                       u.status AS user_status
                FROM cloud_refresh_tokens r
                JOIN cloud_sessions s ON s.session_id = r.session_id
                JOIN cloud_users u ON u.user_id = s.user_id
                WHERE r.token_hash = ?
                """,
                (_hash_token(refresh_token),),
            ).fetchone()
            if row is None:
                raise CloudAuthError(
                    "刷新凭证无效",
                    code="refresh_invalid",
                    status_code=401,
                )
            if row["used_at"] is not None:
                db.execute(
                    "UPDATE cloud_refresh_tokens SET revoked_at = ? "
                    "WHERE family_id = ? AND revoked_at IS NULL",
                    (_stamp(), row["family_id"]),
                )
                db.execute(
                    "UPDATE cloud_sessions SET revoked_at = ?, revoke_reason = ? "
                    "WHERE session_id = ? AND revoked_at IS NULL",
                    (_stamp(), "refresh_replay", row["session_id"]),
                )
                self._log_event(
                    db,
                    event_type="refresh",
                    result="replay_detected",
                    user_id=row["user_id"],
                    session_id=row["session_id"],
                    device_id=row["device_id"],
                    ip_address=ip_address,
                    user_agent=user_agent,
                )
                db.execute("COMMIT")
                raise CloudAuthError(
                    "刷新凭证无效",
                    code="refresh_replayed",
                    status_code=401,
                )
            if csrf_token is not None and not hmac.compare_digest(
                str(row["csrf_secret_hash"] or ""),
                _hash_token(csrf_token),
            ):
                raise CloudAuthError(
                    "CSRF 凭证无效",
                    code="csrf_invalid",
                    status_code=403,
                )
            if (
                row["revoked_at"] is not None
                or row["session_revoked_at"] is not None
                or datetime.fromisoformat(row["expires_at"]) <= _now()
                or row["user_status"] != "active"
                or int(row["auth_epoch"]) != current_epoch
                or int(row["session_auth_epoch"]) != current_epoch
            ):
                raise CloudAuthError(
                    "刷新凭证无效",
                    code="refresh_invalid",
                    status_code=401,
                )
            now = _now()
            access_token = secrets.token_urlsafe(32)
            next_refresh = secrets.token_urlsafe(48)
            access_expires = now + timedelta(
                minutes=max(1, self.settings.cloud_auth_access_token_minutes)
            )
            refresh_expires = now + timedelta(
                days=max(1, self.settings.cloud_auth_refresh_token_days)
            )
            db.execute(
                "UPDATE cloud_refresh_tokens SET used_at = ? WHERE refresh_id = ?",
                (_stamp(now), row["refresh_id"]),
            )
            db.execute(
                "UPDATE cloud_devices SET last_seen_at = ? "
                "WHERE device_id = ? AND user_id = ?",
                (_stamp(now), row["device_id"], row["user_id"]),
            )
            db.execute(
                """
                UPDATE cloud_sessions
                SET access_token_hash = ?, last_seen_at = ?, expires_at = ?
                WHERE session_id = ?
                """,
                (
                    _hash_token(access_token),
                    _stamp(now),
                    _stamp(access_expires),
                    row["session_id"],
                ),
            )
            db.execute(
                """
                INSERT INTO cloud_refresh_tokens(
                    refresh_id, session_id, family_id, token_hash,
                    parent_refresh_id, issued_at, expires_at, auth_epoch
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"rt_{uuid.uuid4().hex}",
                    row["session_id"],
                    row["family_id"],
                    _hash_token(next_refresh),
                    row["refresh_id"],
                    _stamp(now),
                    _stamp(refresh_expires),
                    current_epoch,
                ),
            )
            user = db.execute(
                "SELECT * FROM cloud_users WHERE user_id = ?", (row["user_id"],)
            ).fetchone()
            self._log_event(
                db,
                event_type="refresh",
                result="success",
                user_id=row["user_id"],
                session_id=row["session_id"],
                device_id=row["device_id"],
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.execute("COMMIT")
            return {
                "user": self._public_user(user),
                "session_id": row["session_id"],
                "device_id": row["device_id"],
                "access_token": access_token,
                "refresh_token": next_refresh,
                "access_expires_at": _stamp(access_expires),
                "refresh_expires_at": _stamp(refresh_expires),
            }
        except Exception:
            try:
                db.execute("ROLLBACK")
            except sqlite3.DatabaseError:
                pass
            raise
        finally:
            db.close()

    def login_with_code(
        self,
        *,
        channel: str,
        identifier: str,
        code: str,
        device_name: str,
        platform: str,
        ip_address: str = "",
        user_agent: str = "",
    ) -> dict[str, Any]:
        normalized = _normalize_identifier(channel, identifier)
        db = self._connect()
        code_verified = False
        try:
            db.execute("BEGIN IMMEDIATE")
            self._consume_code(
                db,
                purpose="login",
                channel=channel,
                normalized_identifier=normalized,
                code=code,
            )
            code_verified = True
            user = self._identity_user(
                db,
                provider=channel,
                normalized_identifier=normalized,
            )
            if user is None or user["status"] != "active":
                raise CloudAuthError(
                    "账号不可用",
                    code="account_not_active",
                    status_code=403,
                )
            result = self._new_session(
                db,
                user=user,
                device_name=device_name,
                platform=platform,
            )
            self._log_event(
                db,
                event_type="login_code",
                result="success",
                user_id=user["user_id"],
                session_id=result["session_id"],
                device_id=result["device_id"],
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.execute("COMMIT")
            return result
        except Exception:
            try:
                db.execute("ROLLBACK" if code_verified else "COMMIT")
            except sqlite3.DatabaseError:
                pass
            raise
        finally:
            db.close()

    def _identity_for_logout(
        self,
        *,
        access_token: str,
        refresh_token: str,
    ) -> dict[str, Any]:
        try:
            return self.authenticate_access(access_token)
        except CloudAuthError as access_error:
            access_failure = access_error
            if not refresh_token:
                raise
        db = self._connect()
        try:
            current_epoch = self._current_epoch(db)
            row = db.execute(
                """
                SELECT s.session_id, s.user_id, s.device_id, s.auth_epoch
                FROM cloud_refresh_tokens r
                JOIN cloud_sessions s ON s.session_id = r.session_id
                WHERE r.token_hash = ?
                ORDER BY r.issued_at DESC
                LIMIT 1
                """,
                (_hash_token(refresh_token),),
            ).fetchone()
        finally:
            db.close()
        if row is None or int(row["auth_epoch"]) != current_epoch:
            raise access_failure
        return {
            "session_id": row["session_id"],
            "user_id": row["user_id"],
            "device_id": row["device_id"],
        }

    def logout(
        self,
        *,
        access_token: str,
        csrf_token: str,
        refresh_token: str = "",
    ) -> None:
        identity = self._identity_for_logout(
            access_token=access_token,
            refresh_token=refresh_token,
        )
        self.validate_csrf(identity["session_id"], csrf_token)
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "UPDATE cloud_sessions SET revoked_at = ?, revoke_reason = ? "
                "WHERE session_id = ? AND revoked_at IS NULL",
                (_stamp(), "logout", identity["session_id"]),
            )
            db.execute(
                "UPDATE cloud_refresh_tokens SET revoked_at = ? "
                "WHERE session_id = ? AND revoked_at IS NULL",
                (_stamp(), identity["session_id"]),
            )
            self._log_event(
                db,
                event_type="logout",
                result="success",
                user_id=identity["user_id"],
                session_id=identity["session_id"],
                device_id=identity["device_id"],
            )
            db.execute("COMMIT")
        finally:
            db.close()

    def logout_all(
        self,
        *,
        access_token: str,
        csrf_token: str,
        refresh_token: str = "",
    ) -> None:
        identity = self._identity_for_logout(
            access_token=access_token,
            refresh_token=refresh_token,
        )
        self.validate_csrf(identity["session_id"], csrf_token)
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "UPDATE cloud_sessions SET revoked_at = ?, revoke_reason = ? "
                "WHERE user_id = ? AND revoked_at IS NULL",
                (_stamp(), "logout_all", identity["user_id"]),
            )
            db.execute(
                "UPDATE cloud_refresh_tokens SET revoked_at = ? "
                "WHERE session_id IN (SELECT session_id FROM cloud_sessions "
                "WHERE user_id = ?) AND revoked_at IS NULL",
                (_stamp(), identity["user_id"]),
            )
            self._log_event(
                db,
                event_type="logout_all",
                result="success",
                user_id=identity["user_id"],
                session_id=identity["session_id"],
                device_id=identity["device_id"],
            )
            db.execute("COMMIT")
        finally:
            db.close()

    def cleanup_expired(self, *, now: datetime | None = None) -> dict[str, int]:
        current = now or _now()
        code_cutoff = _stamp(
            current
            - timedelta(days=max(1, self.settings.cloud_auth_code_retention_days))
        )
        token_cutoff = _stamp(
            current
            - timedelta(days=max(1, self.settings.cloud_auth_token_retention_days))
        )
        log_cutoff = _stamp(
            current
            - timedelta(days=max(1, self.settings.cloud_auth_log_retention_days))
        )
        rate_cutoff = int(current.timestamp())
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            self._current_epoch(db)
            rate_limits = db.execute(
                "DELETE FROM auth_rate_limits WHERE expires_at < ?",
                (rate_cutoff,),
            ).rowcount
            verification_codes = db.execute(
                "DELETE FROM verification_codes WHERE expires_at < ?",
                (code_cutoff,),
            ).rowcount
            db.execute(
                """
                UPDATE legacy_migration_codes
                SET status = 'expired'
                WHERE status = 'active' AND expires_at < ?
                """,
                (_stamp(current),),
            )
            legacy_migration_codes = db.execute(
                """
                DELETE FROM legacy_migration_codes
                WHERE status <> 'active' AND expires_at < ?
                """,
                (code_cutoff,),
            ).rowcount
            refresh_tokens = db.execute(
                "DELETE FROM cloud_refresh_tokens WHERE expires_at < ?",
                (token_cutoff,),
            ).rowcount
            sessions = db.execute(
                """
                DELETE FROM cloud_sessions
                WHERE expires_at < ?
                  AND NOT EXISTS (
                      SELECT 1 FROM cloud_refresh_tokens r
                      WHERE r.session_id = cloud_sessions.session_id
                  )
                """,
                (token_cutoff,),
            ).rowcount
            login_logs = db.execute(
                "DELETE FROM login_logs WHERE created_at < ?",
                (log_cutoff,),
            ).rowcount
            db.commit()
            return {
                "rate_limits": max(0, rate_limits),
                "verification_codes": max(0, verification_codes),
                "legacy_migration_codes": max(0, legacy_migration_codes),
                "refresh_tokens": max(0, refresh_tokens),
                "sessions": max(0, sessions),
                "login_logs": max(0, login_logs),
            }
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
