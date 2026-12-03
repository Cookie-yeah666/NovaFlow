from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest

from app.auth.cloud_store import (
    CLOUD_AUTH_MIGRATION_1,
    CloudAuthStore,
    initialize_cloud_auth,
)
from app.config import Settings
from app.desktop.migrations import DatabaseMigration


EXPECTED_TABLES = {
    "auth_rate_limits",
    "cloud_invite_codes",
    "cloud_credentials",
    "cloud_devices",
    "cloud_identities",
    "cloud_auth_meta",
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
}


def _settings(tmp_path: Path, *, enabled: bool = True) -> Settings:
    return Settings(
        data_dir=tmp_path,
        cloud_auth_enabled=enabled,
        cloud_auth_db="cloud_auth.db",
        cloud_auth_checkpoint_dir="cloud_auth_checkpoints",
    )


def _insert_cloud_user(database: Path, user_id: str) -> None:
    with sqlite3.connect(database) as db:
        db.execute(
            """
            INSERT INTO cloud_users(
                user_id, status, display_name, school_code, student_id,
                created_at, updated_at
            ) VALUES (?, 'active', ?, '', ?, ?, ?)
            """,
            (
                user_id,
                user_id,
                user_id,
                "2026-11-29T00:00:00+00:00",
                "2026-11-29T00:00:00+00:00",
            ),
        )


def _insert_legacy_candidate(
    database: Path,
    *,
    link_id: str,
    legacy_user_id: str,
    cloud_user_id: str,
    status: str = "candidate",
    proof_method: str = "",
    proof_hash: str = "",
    confirmed_at: str | None = None,
) -> None:
    with sqlite3.connect(database) as db:
        db.execute(
            """
            INSERT INTO legacy_identity_links(
                link_id, source_scope, legacy_user_id, cloud_user_id, status,
                proof_method, proof_hash, created_at, confirmed_at
            ) VALUES (?, 'desktop:test-device', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                link_id,
                legacy_user_id,
                cloud_user_id,
                status,
                proof_method,
                proof_hash,
                "2026-11-29T00:00:00+00:00",
                confirmed_at,
            ),
        )


def test_disabled_flag_does_not_create_cloud_auth_database(tmp_path: Path) -> None:
    settings = _settings(tmp_path, enabled=False)

    store = initialize_cloud_auth(settings)

    assert store is None
    assert not settings.cloud_auth_db_path.exists()
    assert not settings.auth_db_path.exists()


def test_initialize_creates_versioned_schema_and_recovery_points(tmp_path: Path) -> None:
    settings = _settings(tmp_path)

    store = initialize_cloud_auth(settings)

    assert store is not None
    assert settings.cloud_auth_db_path.is_file()
    with sqlite3.connect(settings.cloud_auth_db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 5
        assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        tables = {
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        }
    assert tables == EXPECTED_TABLES

    status = store.status()
    assert status["schema_version"] == 5
    assert status["integrity"] == "ok"
    assert set(status["tables"]) == EXPECTED_TABLES
    for field in ("pre_recovery_point", "post_recovery_point"):
        recovery_point = Path(status[field])
        assert recovery_point.is_dir()
        assert (recovery_point / "manifest.json").is_file()
        assert (recovery_point / "sha256sums.txt").is_file()
        assert (recovery_point / "checks.json").is_file()
        assert (recovery_point / "restore-instructions.md").is_file()
        assert (recovery_point / "databases" / "cloud_auth.db").is_file()


def test_initialize_is_idempotent_and_preserves_existing_rows(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store = initialize_cloud_auth(settings)
    assert store is not None
    _insert_cloud_user(settings.cloud_auth_db_path, "usr_existing")
    first_status = store.status()
    checkpoint_dirs_before = {
        path.name
        for path in settings.cloud_auth_checkpoint_path.iterdir()
        if path.is_dir() and path.name.startswith("batch1-")
    }

    second = store.initialize()

    with sqlite3.connect(settings.cloud_auth_db_path) as db:
        assert db.execute(
            "SELECT display_name FROM cloud_users WHERE user_id = 'usr_existing'"
        ).fetchone()[0] == "usr_existing"
        assert db.execute("PRAGMA user_version").fetchone()[0] == 5
    checkpoint_dirs_after = {
        path.name
        for path in settings.cloud_auth_checkpoint_path.iterdir()
        if path.is_dir() and path.name.startswith("batch1-")
    }
    assert second["schema_version"] == 5
    assert checkpoint_dirs_after == checkpoint_dirs_before
    assert second["pre_recovery_point"] == first_status["pre_recovery_point"]
    assert second["post_recovery_point"] == first_status["post_recovery_point"]
    assert Path(second["pre_recovery_point"]).is_dir()
    assert Path(second["post_recovery_point"]).is_dir()


def test_initialize_does_not_modify_legacy_auth_database(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    with sqlite3.connect(settings.auth_db_path) as db:
        db.execute("CREATE TABLE local_users(user_id TEXT PRIMARY KEY, marker TEXT)")
        db.execute("INSERT INTO local_users VALUES ('legacy', 'preserve me')")
    before = hashlib.sha256(settings.auth_db_path.read_bytes()).hexdigest()

    store = initialize_cloud_auth(settings)

    assert store is not None
    assert hashlib.sha256(settings.auth_db_path.read_bytes()).hexdigest() == before
    with sqlite3.connect(settings.auth_db_path) as db:
        assert db.execute("SELECT marker FROM local_users").fetchone()[0] == "preserve me"


def test_version_one_cloud_auth_database_migrates_to_epoch_schema(
    tmp_path: Path,
) -> None:
    database = tmp_path / "cloud_auth_v1.db"
    sqlite3.connect(database).close()
    DatabaseMigration(database, tmp_path / "migrations").migrate(
        1,
        CLOUD_AUTH_MIGRATION_1,
    )

    store = CloudAuthStore(database, tmp_path / "cloud_auth_checkpoints")
    result = store.initialize()

    assert result["schema_version"] == 5
    with sqlite3.connect(database) as db:
        session_columns = {
            row[1] for row in db.execute("PRAGMA table_info(cloud_sessions)")
        }
        refresh_columns = {
            row[1]
            for row in db.execute("PRAGMA table_info(cloud_refresh_tokens)")
        }
        meta_keys = {
            row[0] for row in db.execute("SELECT meta_key FROM cloud_auth_meta")
        }
    assert "auth_epoch" in session_columns
    assert "auth_epoch" in refresh_columns
    assert {"auth_epoch", "auth_authority_id"} <= meta_keys


def test_candidate_rows_can_compete_but_only_one_confirmed_claim_is_allowed(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    store = initialize_cloud_auth(settings)
    assert store is not None
    _insert_cloud_user(settings.cloud_auth_db_path, "usr_a")
    _insert_cloud_user(settings.cloud_auth_db_path, "usr_b")
    _insert_legacy_candidate(
        settings.cloud_auth_db_path,
        link_id="link_a",
        legacy_user_id="old-owner",
        cloud_user_id="usr_a",
    )
    _insert_legacy_candidate(
        settings.cloud_auth_db_path,
        link_id="link_b",
        legacy_user_id="old-owner",
        cloud_user_id="usr_b",
    )
    with sqlite3.connect(settings.cloud_auth_db_path) as db:
        db.execute(
            """
            UPDATE legacy_identity_links
            SET status = 'confirmed',
                proof_method = 'migration_code',
                proof_hash = 'proof-a',
                confirmed_at = '2026-11-29T00:00:00+00:00'
            WHERE link_id = 'link_a'
            """
        )

    with pytest.raises(sqlite3.IntegrityError):
        with sqlite3.connect(settings.cloud_auth_db_path) as db:
            db.execute(
                """
                UPDATE legacy_identity_links
                SET status = 'confirmed',
                    proof_method = 'migration_code',
                    proof_hash = 'proof-b',
                    confirmed_at = '2026-11-29T00:00:00+00:00'
                WHERE link_id = 'link_b'
                """
            )


def test_confirmed_legacy_claim_requires_proof_and_confirmation_time(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    store = initialize_cloud_auth(settings)
    assert store is not None
    _insert_cloud_user(settings.cloud_auth_db_path, "usr_a")

    with pytest.raises(sqlite3.IntegrityError):
        _insert_legacy_candidate(
            settings.cloud_auth_db_path,
            link_id="invalid-confirmed",
            legacy_user_id="old-owner",
            cloud_user_id="usr_a",
            status="confirmed",
        )
    with sqlite3.connect(settings.cloud_auth_db_path) as db:
        assert db.execute(
            "SELECT COUNT(*) FROM legacy_identity_links"
        ).fetchone()[0] == 0
