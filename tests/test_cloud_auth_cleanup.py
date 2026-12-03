from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.auth.cloud_service import CloudAuthService
from app.auth.cloud_store import initialize_cloud_auth
from app.auth.control import AuthControlStore
from app.config import Settings


class Sender:
    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []

    def send(self, **values: str) -> None:
        self.messages.append(values)


def _service(tmp_path: Path) -> tuple[Settings, CloudAuthService]:
    settings = Settings(
        data_dir=tmp_path / "data",
        cloud_auth_enabled=True,
        cloud_auth_control_db=tmp_path / "control" / "auth_control.db",
        cloud_auth_code_retention_days=7,
        cloud_auth_token_retention_days=90,
        cloud_auth_log_retention_days=180,
    )
    store = initialize_cloud_auth(settings)
    assert store is not None
    control = AuthControlStore(settings.cloud_auth_control_db_path)
    control.initialize()
    sender = Sender()
    service = CloudAuthService(settings, store, sender, auth_control=control)
    service.request_registration_code(channel="email", identifier="cleanup@example.com")
    service.confirm_email_registration(
        email="cleanup@example.com",
        code=sender.messages[-1]["code"],
        password="CorrectHorseBatteryStaple!",
        display_name="cleanup",
        username=None,
        device_name="pytest-device",
        platform="windows",
    )
    return settings, service


def test_cleanup_removes_only_data_past_retention(tmp_path: Path) -> None:
    settings, service = _service(tmp_path)
    now = datetime.now(timezone.utc)
    old = (now - timedelta(days=400)).isoformat(timespec="seconds")
    db = sqlite3.connect(settings.cloud_auth_db_path)
    try:
        db.execute("UPDATE verification_codes SET expires_at = ?", (old,))
        db.execute("UPDATE cloud_refresh_tokens SET expires_at = ?", (old,))
        db.execute("UPDATE cloud_sessions SET expires_at = ?", (old,))
        db.execute("UPDATE login_logs SET created_at = ?", (old,))
        user_id = db.execute("SELECT user_id FROM cloud_users LIMIT 1").fetchone()[0]
        db.execute(
            """
            INSERT INTO legacy_migration_codes(
                code_id, source_scope, legacy_user_id, cloud_user_id,
                device_id, code_hash, status, attempt_count, expires_at, created_at
            ) VALUES (
                'old-code', 'desktop:test', 'old-user', ?, 'device',
                '$argon2id$placeholder', 'active', 0, ?, ?
            )
            """,
            (user_id, old, old),
        )
        db.execute(
            "INSERT INTO auth_rate_limits VALUES ('expired', 0, 1, 1, ?)",
            (old,),
        )
        db.commit()
    finally:
        db.close()

    result = service.cleanup_expired(now=now)

    assert result["verification_codes"] == 1
    assert result["refresh_tokens"] == 1
    assert result["sessions"] == 1
    assert result["login_logs"] >= 1
    assert result["legacy_migration_codes"] == 1
    assert result["rate_limits"] == 1


def test_cleanup_preserves_unexpired_sessions_and_tokens(tmp_path: Path) -> None:
    settings, service = _service(tmp_path)

    result = service.cleanup_expired()

    assert result["refresh_tokens"] == 0
    assert result["sessions"] == 0
    with sqlite3.connect(settings.cloud_auth_db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM cloud_sessions").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM cloud_refresh_tokens").fetchone()[0] == 1
