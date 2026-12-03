from __future__ import annotations

import hashlib
import secrets
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.auth.cloud_store import initialize_cloud_auth
from app.auth.legacy_migration import LegacyMigrationError, LegacyMigrationService
from app.config import Settings


def _password_hash(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        120_000,
    ).hex()


def _legacy_auth_db(path: Path) -> None:
    salt = secrets.token_hex(16)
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
                _password_hash("legacy-password", salt),
                "legacy@example.com",
                "2026-11-01T00:00:00+00:00",
                "2026-11-01T00:00:00+00:00",
            ),
        )
        db.commit()
    finally:
        db.close()


def _cloud_user(path: Path, user_id: str, display_name: str) -> None:
    db = sqlite3.connect(path)
    try:
        db.execute(
            """
            INSERT INTO cloud_users(
                user_id, status, display_name, school_code, student_id,
                created_at, updated_at
            ) VALUES (?, 'active', ?, '', NULL, ?, ?)
            """,
            (
                user_id,
                display_name,
                "2026-11-29T00:00:00+00:00",
                "2026-11-29T00:00:00+00:00",
            ),
        )
        db.commit()
    finally:
        db.close()


def _setup(tmp_path: Path) -> tuple[Settings, LegacyMigrationService]:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    settings = Settings(
        data_dir=data_dir,
        cloud_auth_enabled=True,
        cloud_auth_db="cloud_auth.db",
        cloud_auth_control_db=tmp_path / "control" / "auth_control.db",
        cloud_auth_legacy_migration_enabled=True,
        cloud_auth_legacy_code_ttl_minutes=10,
        cloud_auth_legacy_code_max_attempts=5,
    )
    _legacy_auth_db(settings.auth_db_path)
    learning = sqlite3.connect(settings.learning_db_path)
    try:
        learning.execute("CREATE TABLE learning_tasks(id TEXT PRIMARY KEY, owner_id TEXT)")
        learning.executemany(
            "INSERT INTO learning_tasks VALUES (?, ?)",
            [
                ("task-1", "legacy-user-1"),
                ("task-2", "legacy-user-1"),
                ("task-3", "guest-example"),
            ],
        )
        learning.commit()
    finally:
        learning.close()
    exams = sqlite3.connect(settings.exams_db_path)
    try:
        exams.execute("CREATE TABLE exam_bank_questions(id TEXT PRIMARY KEY, owner_id TEXT)")
        exams.execute(
            "INSERT INTO exam_bank_questions VALUES ('question-1', 'legacy-user-1')"
        )
        exams.commit()
    finally:
        exams.close()

    store = initialize_cloud_auth(settings)
    assert store is not None
    _cloud_user(settings.cloud_auth_db_path, "usr_target", "新同学")
    _cloud_user(settings.cloud_auth_db_path, "usr_other", "另一位")
    return settings, LegacyMigrationService(settings, store)


def test_scan_uses_read_only_legacy_and_business_sources(tmp_path: Path) -> None:
    settings, migration = _setup(tmp_path)
    auth_before = hashlib.sha256(settings.auth_db_path.read_bytes()).hexdigest()

    report = migration.scan(source_scope="desktop:test-device")

    assert auth_before == hashlib.sha256(settings.auth_db_path.read_bytes()).hexdigest()
    assert report["legacy_account_count"] == 1
    account = report["accounts"][0]
    assert account["legacy_user_id"] == "legacy-user-1"
    assert account["mapping_status"] == "unmapped"
    assert account["business_reference_count"] == 3
    assert report["unmatched_owner_ids"] == ["guest-example"]
    assert "password_hash" not in account


def test_scan_detects_matching_cloud_identity_without_auto_confirming(
    tmp_path: Path,
) -> None:
    settings, migration = _setup(tmp_path)
    with sqlite3.connect(settings.cloud_auth_db_path) as db:
        db.execute(
            """
            INSERT INTO cloud_identities(
                identity_id, user_id, provider, subject,
                normalized_identifier, verified_at, created_at
            ) VALUES (
                'email-match', 'usr_target', 'email', 'legacy@example.com',
                'legacy@example.com', '2026-11-29T00:00:00+00:00',
                '2026-11-29T00:00:00+00:00'
            )
            """
        )

    report = migration.scan(source_scope="desktop:test-device")

    account = report["accounts"][0]
    assert account["mapping_status"] == "possible_match"
    assert account["candidate_cloud_user_ids"] == ["usr_target"]
    with sqlite3.connect(settings.cloud_auth_db_path) as db:
        assert db.execute(
            "SELECT COUNT(*) FROM legacy_identity_links WHERE status='confirmed'"
        ).fetchone()[0] == 0


def test_scan_marks_duplicate_legacy_identifiers_as_conflict(
    tmp_path: Path,
) -> None:
    settings, migration = _setup(tmp_path)
    salt = secrets.token_hex(16)
    db = sqlite3.connect(settings.auth_db_path)
    try:
        db.execute(
            """
            INSERT INTO local_users(
                user_id, student_id, username, name, display_name,
                password_salt, password_hash, email, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "legacy-user-2",
                "20260002",
                "legacy_two",
                "重复同学",
                "重复同学",
                salt,
                _password_hash("another-password", salt),
                "legacy@example.com",
                "2026-11-01T00:00:00+00:00",
                "2026-11-01T00:00:00+00:00",
            ),
        )
        db.commit()
    finally:
        db.close()

    report = migration.scan(source_scope="desktop:test-device")

    accounts = {item["legacy_user_id"]: item for item in report["accounts"]}
    assert accounts["legacy-user-1"]["mapping_status"] == "conflict"
    assert accounts["legacy-user-2"]["mapping_status"] == "conflict"
    assert accounts["legacy-user-1"]["duplicate_identifiers"] == ["email"]


def test_migration_code_is_hashed_and_consumed_once(tmp_path: Path) -> None:
    settings, migration = _setup(tmp_path)

    issued = migration.issue_migration_code(
        source_scope="desktop:test-device",
        legacy_user_id="legacy-user-1",
        cloud_user_id="usr_target",
        device_id="device-1",
    )
    assert len(issued["migration_code"]) == 9
    with sqlite3.connect(settings.cloud_auth_db_path) as db:
        stored = db.execute(
            "SELECT code_hash, status FROM legacy_migration_codes"
        ).fetchone()
        candidate = db.execute(
            "SELECT cloud_user_id, status FROM legacy_identity_links"
        ).fetchone()
    assert stored[0].startswith("$argon2id$")
    assert issued["migration_code"].replace("-", "") not in stored[0]
    assert stored[1] == "active"
    assert candidate == ("usr_target", "candidate")
    pre_report = migration.scan(source_scope="desktop:test-device")
    assert pre_report["accounts"][0]["mapping_status"] == "candidate"
    assert pre_report["accounts"][0]["candidate_cloud_user_ids"] == ["usr_target"]

    result = migration.confirm_legacy_account(
        source_scope="desktop:test-device",
        legacy_user_id="legacy-user-1",
        cloud_user_id="usr_target",
        migration_code=issued["migration_code"],
        legacy_password="legacy-password",
        device_id="device-1",
    )
    assert result["status"] == "confirmed"
    report = migration.scan(source_scope="desktop:test-device")
    assert report["accounts"][0]["mapping_status"] == "confirmed"
    assert report["accounts"][0]["confirmed_cloud_user_id"] == "usr_target"
    with pytest.raises(LegacyMigrationError, match="迁移码无效"):
        migration.confirm_legacy_account(
            source_scope="desktop:test-device",
            legacy_user_id="legacy-user-1",
            cloud_user_id="usr_target",
            migration_code=issued["migration_code"],
            legacy_password="legacy-password",
            device_id="device-1",
        )


def test_confirmed_legacy_account_cannot_be_rebound(tmp_path: Path) -> None:
    _, migration = _setup(tmp_path)
    first = migration.issue_migration_code(
        source_scope="desktop:test-device",
        legacy_user_id="legacy-user-1",
        cloud_user_id="usr_target",
        device_id="device-1",
    )
    migration.confirm_legacy_account(
        source_scope="desktop:test-device",
        legacy_user_id="legacy-user-1",
        cloud_user_id="usr_target",
        migration_code=first["migration_code"],
        legacy_password="legacy-password",
        device_id="device-1",
    )

    with pytest.raises(LegacyMigrationError):
        migration.issue_migration_code(
            source_scope="desktop:test-device",
            legacy_user_id="legacy-user-1",
            cloud_user_id="usr_other",
            device_id="device-1",
        )


def test_wrong_migration_proof_is_rate_limited_and_not_consumed(
    tmp_path: Path,
) -> None:
    _, migration = _setup(tmp_path)
    issued = migration.issue_migration_code(
        source_scope="desktop:test-device",
        legacy_user_id="legacy-user-1",
        cloud_user_id="usr_target",
        device_id="device-1",
    )

    for _ in range(5):
        with pytest.raises(LegacyMigrationError):
            migration.confirm_legacy_account(
                source_scope="desktop:test-device",
                legacy_user_id="legacy-user-1",
                cloud_user_id="usr_target",
                migration_code="AAAA-AAAA",
                legacy_password="wrong-password",
                device_id="device-1",
            )

    with pytest.raises(LegacyMigrationError) as limited:
        migration.confirm_legacy_account(
            source_scope="desktop:test-device",
            legacy_user_id="legacy-user-1",
            cloud_user_id="usr_target",
            migration_code=issued["migration_code"],
            legacy_password="legacy-password",
            device_id="device-1",
        )
    assert limited.value.code == "legacy_migration_attempts_exceeded"


def test_migration_code_is_bound_to_source_scope(tmp_path: Path) -> None:
    _, migration = _setup(tmp_path)
    issued = migration.issue_migration_code(
        source_scope="desktop:test-device",
        legacy_user_id="legacy-user-1",
        cloud_user_id="usr_target",
        device_id="device-1",
    )

    with pytest.raises(LegacyMigrationError) as invalid:
        migration.confirm_legacy_account(
            source_scope="desktop:another-device",
            legacy_user_id="legacy-user-1",
            cloud_user_id="usr_target",
            migration_code=issued["migration_code"],
            legacy_password="legacy-password",
            device_id="device-1",
        )
    assert invalid.value.code == "legacy_migration_code_invalid"


def test_concurrent_same_migration_code_confirms_once(tmp_path: Path) -> None:
    _, migration = _setup(tmp_path)
    issued = migration.issue_migration_code(
        source_scope="desktop:test-device",
        legacy_user_id="legacy-user-1",
        cloud_user_id="usr_target",
        device_id="device-1",
    )
    barrier = threading.Barrier(2)

    def confirm() -> str:
        barrier.wait()
        try:
            migration.confirm_legacy_account(
                source_scope="desktop:test-device",
                legacy_user_id="legacy-user-1",
                cloud_user_id="usr_target",
                migration_code=issued["migration_code"],
                legacy_password="legacy-password",
                device_id="device-1",
            )
            return "success"
        except LegacyMigrationError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(confirm), pool.submit(confirm)]
        results = [future.result() for future in futures]

    assert sorted(results) == ["legacy_migration_code_invalid", "success"]


def test_mapping_and_code_consumption_roll_back_together_on_database_failure(
    tmp_path: Path,
) -> None:
    settings, migration = _setup(tmp_path)
    issued = migration.issue_migration_code(
        source_scope="desktop:test-device",
        legacy_user_id="legacy-user-1",
        cloud_user_id="usr_target",
        device_id="device-1",
    )
    db = sqlite3.connect(settings.cloud_auth_db_path)
    try:
        db.execute(
            """
            CREATE TRIGGER fail_migration_log
            BEFORE INSERT ON login_logs
            BEGIN
                SELECT RAISE(ABORT, 'forced migration log failure');
            END
            """
        )
        db.commit()
    finally:
        db.close()

    with pytest.raises(Exception):
        migration.confirm_legacy_account(
            source_scope="desktop:test-device",
            legacy_user_id="legacy-user-1",
            cloud_user_id="usr_target",
            migration_code=issued["migration_code"],
            legacy_password="legacy-password",
            device_id="device-1",
        )

    with sqlite3.connect(settings.cloud_auth_db_path) as db:
        assert db.execute(
            "SELECT status FROM legacy_migration_codes"
        ).fetchone()[0] == "active"
        assert db.execute(
            "SELECT COUNT(*) FROM legacy_identity_links WHERE status='confirmed'"
        ).fetchone()[0] == 0


def test_migration_code_issue_fails_closed_on_auth_epoch_mismatch(
    tmp_path: Path,
) -> None:
    settings, migration = _setup(tmp_path)
    db = sqlite3.connect(settings.cloud_auth_db_path)
    try:
        db.execute(
            "UPDATE cloud_auth_meta SET meta_value = '999' "
            "WHERE meta_key = 'auth_epoch'"
        )
        db.commit()
    finally:
        db.close()

    with pytest.raises(LegacyMigrationError) as mismatch:
        migration.issue_migration_code(
            source_scope="desktop:test-device",
            legacy_user_id="legacy-user-1",
            cloud_user_id="usr_target",
            device_id="device-1",
        )
    assert mismatch.value.code == "legacy_auth_epoch_invalid"
