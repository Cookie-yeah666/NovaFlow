from __future__ import annotations

import hashlib
import secrets
import sqlite3
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes_legacy_migration import router
from app.auth.cloud_service import CloudAuthService
from app.auth.cloud_store import initialize_cloud_auth
from app.auth.control import AuthControlStore
from app.auth.legacy_migration import LegacyMigrationService
from app.config import Settings


class Sender:
    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []

    def send(self, **values: str) -> None:
        self.messages.append(values)


def _legacy_database(path: Path) -> None:
    salt = secrets.token_hex(16)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        b"legacy-password",
        bytes.fromhex(salt),
        120_000,
    ).hex()
    db = sqlite3.connect(path)
    try:
        db.executescript(
            """
            CREATE TABLE local_users (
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
            CREATE TABLE local_sessions (
                token TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        db.execute(
            """
            INSERT INTO local_users(
                user_id, student_id, username, name, display_name,
                password_salt, password_hash, email, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "legacy-user-1",
                "20260001",
                "legacy_one",
                "旧同学",
                "旧同学",
                salt,
                password_hash,
                "legacy@example.com",
                "2026-11-01T00:00:00+00:00",
                "2026-11-01T00:00:00+00:00",
            ),
        )
        db.commit()
    finally:
        db.close()


def _client(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path / "data",
        cloud_auth_enabled=True,
        cloud_auth_legacy_migration_enabled=True,
        cloud_auth_control_db=tmp_path / "control" / "auth_control.db",
    )
    settings.data_dir.mkdir(parents=True)
    _legacy_database(settings.auth_db_path)
    store = initialize_cloud_auth(settings)
    assert store is not None
    control = AuthControlStore(settings.cloud_auth_control_db_path)
    control.initialize()
    sender = Sender()
    cloud_auth = CloudAuthService(settings, store, sender, auth_control=control)
    cloud_auth.request_registration_code(
        channel="email",
        identifier="new@example.com",
    )
    session = cloud_auth.confirm_email_registration(
        email="new@example.com",
        code=sender.messages[-1]["code"],
        password="CorrectHorseBatteryStaple!",
        display_name="新同学",
        username=None,
        device_name="pytest-device",
        platform="windows",
    )
    migration = LegacyMigrationService(settings, store)
    migration_code = migration.issue_migration_code(
        source_scope="desktop:test-device",
        legacy_user_id="legacy-user-1",
        cloud_user_id=session["user"]["user_id"],
        device_id=session["device_id"],
    )["migration_code"]
    app = FastAPI()
    app.state.cloud_auth_service = cloud_auth
    app.state.legacy_migration_service = migration
    from app.runtime import RuntimePolicy, RuntimeRole

    app.state.runtime_policy = RuntimePolicy(RuntimeRole.DESKTOP_LOCAL)
    app.include_router(router, prefix="/api/v1")
    client = TestClient(app)
    return client, session, migration_code


def test_legacy_claim_requires_auth_and_csrf(tmp_path: Path) -> None:
    client, session, migration_code = _client(tmp_path)

    response = client.post(
        "/api/v1/auth/legacy/claim",
        headers={
            "Cookie": (
                "studyforge_cloud_access="
                f"{session['access_token']}"
            )
        },
        json={
            "source_scope": "desktop:test-device",
            "legacy_user_id": "legacy-user-1",
            "migration_code": migration_code,
            "legacy_password": "legacy-password",
        },
    )

    assert response.status_code == 403


def test_legacy_claim_uses_authenticated_cloud_identity(tmp_path: Path) -> None:
    client, session, migration_code = _client(tmp_path)

    response = client.post(
        "/api/v1/auth/legacy/claim",
        headers={
            "Cookie": (
                "studyforge_cloud_access="
                f"{session['access_token']}; "
                "studyforge_cloud_csrf="
                f"{session['csrf_token']}"
            ),
            "X-CSRF-Token": session["csrf_token"],
        },
        json={
            "source_scope": "desktop:test-device",
            "legacy_user_id": "legacy-user-1",
            "migration_code": migration_code,
            "legacy_password": "legacy-password",
        },
    )

    assert response.status_code == 200
    assert response.json()["cloud_user_id"] == session["user"]["user_id"]


def test_desktop_local_runtime_can_issue_migration_code(
    tmp_path: Path,
) -> None:
    client, session, _existing_code = _client(tmp_path)

    response = client.post(
        "/api/v1/auth/legacy/migration-code",
        json={
            "source_scope": "desktop:test-device",
            "legacy_user_id": "legacy-user-1",
            "cloud_user_id": session["user"]["user_id"],
            "device_id": session["device_id"],
        },
    )

    assert response.status_code == 200
    assert len(response.json()["migration_code"]) == 9


def test_desktop_local_runtime_can_scan_legacy_accounts(
    tmp_path: Path,
) -> None:
    client, _session, _existing_code = _client(tmp_path)

    response = client.post(
        "/api/v1/auth/legacy/scan",
        json={"source_scope": "desktop:test-device"},
    )

    assert response.status_code == 200
    assert response.json()["legacy_account_count"] == 1
    assert response.json()["accounts"][0]["mapping_status"] == "candidate"


def test_legacy_route_is_not_mounted_without_explicit_flag(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from app.config import reset_settings_cache
    from app.deps import reset_container
    from app.main import create_app

    monkeypatch.setenv("STUDYFORGE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("STUDYFORGE_CLOUD_AUTH_ENABLED", "true")
    monkeypatch.setenv(
        "STUDYFORGE_CLOUD_AUTH_CONTROL_DB",
        str(tmp_path / "control" / "auth_control.db"),
    )
    monkeypatch.delenv("STUDYFORGE_CLOUD_AUTH_LEGACY_MIGRATION_ENABLED", raising=False)
    reset_container()
    reset_settings_cache()
    try:
        app = create_app()
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/auth/legacy/claim",
                json={
                    "source_scope": "desktop:test-device",
                    "legacy_user_id": "legacy-user-1",
                    "migration_code": "AAAA-BBBB",
                    "legacy_password": "test-password",
                },
            )
        assert response.status_code == 404
    finally:
        reset_container()
        reset_settings_cache()
