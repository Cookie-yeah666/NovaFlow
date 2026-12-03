from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from app.auth.cloud_store import initialize_cloud_auth
from app.auth.legacy_data_migration import (
    LegacyDataMigrationError,
    LegacyDataMigrationService,
)
from app.config import Settings


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _cloud_user(path: Path, user_id: str) -> None:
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
                user_id,
                "2026-11-29T00:00:00+00:00",
                "2026-11-29T00:00:00+00:00",
            ),
        )
        db.commit()
    finally:
        db.close()


def _confirmed_link(
    path: Path,
    *,
    source_scope: str,
    legacy_user_id: str,
    cloud_user_id: str,
) -> None:
    db = sqlite3.connect(path)
    try:
        db.execute(
            """
            INSERT INTO legacy_identity_links(
                link_id, source_scope, legacy_user_id, cloud_user_id, status,
                proof_method, proof_hash, created_at, confirmed_at
            ) VALUES (?, ?, ?, ?, 'confirmed', 'test', 'proof', ?, ?)
            """,
            (
                f"link-{legacy_user_id}",
                source_scope,
                legacy_user_id,
                cloud_user_id,
                "2026-11-29T00:00:00+00:00",
                "2026-11-29T00:00:00+00:00",
            ),
        )
        db.commit()
    finally:
        db.close()


def _source_tree(tmp_path: Path) -> tuple[Settings, Path]:
    source = tmp_path / "source-data"
    source.mkdir()
    learning = sqlite3.connect(source / "learning.db")
    try:
        learning.executescript(
            """
            CREATE TABLE learning_tasks(
                id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, title TEXT
            );
            CREATE TABLE learning_ai_conversations(
                id TEXT PRIMARY KEY, owner_id TEXT NOT NULL
            );
            CREATE TABLE learning_ai_messages(
                id TEXT PRIMARY KEY, owner_id TEXT NOT NULL,
                conversation_id TEXT NOT NULL,
                FOREIGN KEY(conversation_id) REFERENCES learning_ai_conversations(id)
            );
            CREATE TABLE learning_message_attachments(
                id TEXT PRIMARY KEY, message_id TEXT NOT NULL,
                FOREIGN KEY(message_id) REFERENCES learning_ai_messages(id)
            );
            CREATE TABLE learning_questions(
                id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, image_path TEXT
            );
            """
        )
        learning.executemany(
            "INSERT INTO learning_tasks VALUES (?, ?, ?)",
            [
                ("a-task", "legacy-a", "A task"),
                ("b-task", "legacy-b", "B task"),
            ],
        )
        learning.executemany(
            "INSERT INTO learning_ai_conversations VALUES (?, ?)",
            [("a-chat", "legacy-a"), ("b-chat", "legacy-b")],
        )
        learning.executemany(
            "INSERT INTO learning_ai_messages VALUES (?, ?, ?)",
            [
                ("a-msg", "legacy-a", "a-chat"),
                ("b-msg", "legacy-b", "b-chat"),
            ],
        )
        learning.execute(
            "INSERT INTO learning_message_attachments VALUES ('a-attachment', 'a-msg')"
        )
        learning.execute(
            "INSERT INTO learning_questions VALUES ('a-q', 'legacy-a', ?)",
            ("learning/images/a.png",),
        )
        learning.commit()
    finally:
        learning.close()

    exams = sqlite3.connect(source / "exams.db")
    try:
        exams.execute(
            "CREATE TABLE exam_bank_questions(id TEXT PRIMARY KEY, owner_id TEXT NOT NULL)"
        )
        exams.executemany(
            "INSERT INTO exam_bank_questions VALUES (?, ?)",
            [("a-exam", "legacy-a"), ("b-exam", "legacy-b")],
        )
        exams.commit()
    finally:
        exams.close()

    for name, table in (
        ("library.db", "library_documents"),
        ("literature.db", "literature_documents"),
        ("agent.db", "agent_tasks"),
        ("sync.db", "sync_records"),
    ):
        db = sqlite3.connect(source / name)
        try:
            db.execute(
                f"CREATE TABLE {table}(id TEXT PRIMARY KEY, owner_id TEXT NOT NULL)"
            )
            db.executemany(
                f"INSERT INTO {table} VALUES (?, ?)",
                [
                    (f"a-{name}", "legacy-a"),
                    (f"b-{name}", "legacy-b"),
                ],
            )
            db.commit()
        finally:
            db.close()

    image = source / "learning" / "images" / "a.png"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"image-content")

    settings = Settings(
        data_dir=tmp_path / "cloud-data",
        cloud_auth_enabled=True,
        cloud_auth_db="cloud_auth.db",
        cloud_auth_control_db=tmp_path / "control" / "auth_control.db",
    )
    store = initialize_cloud_auth(settings)
    assert store is not None
    _cloud_user(settings.cloud_auth_db_path, "usr-x")
    _cloud_user(settings.cloud_auth_db_path, "usr-y")
    _confirmed_link(
        settings.cloud_auth_db_path,
        source_scope="desktop:test-device",
        legacy_user_id="legacy-a",
        cloud_user_id="usr-x",
    )
    _confirmed_link(
        settings.cloud_auth_db_path,
        source_scope="desktop:test-device",
        legacy_user_id="legacy-b",
        cloud_user_id="usr-y",
    )
    return settings, source


def _service(tmp_path: Path):
    settings, source = _source_tree(tmp_path)
    store = initialize_cloud_auth(settings)
    assert store is not None
    return LegacyDataMigrationService(settings, store), source


def test_preview_scans_direct_indirect_and_file_references(
    tmp_path: Path,
) -> None:
    service, source = _service(tmp_path)
    source_hash = _sha(source / "learning.db")

    preview = service.preview(
        source_root=source,
        source_scope="desktop:test-device",
    )

    assert _sha(source / "learning.db") == source_hash
    assert preview["confirmed_mapping_count"] == 2
    assert preview["direct_table_count"] >= 4
    assert preview["file_reference_count"] == 1
    assert preview["missing_file_count"] == 0
    assert preview["conflicts"] == []
    assert any(
        item["table"] == "learning_message_attachments"
        and item["relationship"] == "indirect_foreign_key"
        for item in preview["indirect_tables"]
    )


def test_execute_migrates_owners_idempotently_and_preserves_files(
    tmp_path: Path,
) -> None:
    service, source = _service(tmp_path)
    target = tmp_path / "target-data"
    source_owner_hash = _sha(source / "learning.db")
    image_hash = _sha(source / "learning" / "images" / "a.png")
    batch = service.create_batch(
        source_root=source,
        target_root=target,
        source_scope="desktop:test-device",
    )

    first = service.execute_batch(batch["batch_id"])
    second = service.execute_batch(batch["batch_id"])
    report = service.verify_batch(batch["batch_id"])

    assert first["status"] == "completed"
    assert second["status"] == "completed"
    assert second["transitions"] == 0
    assert report["status"] == "passed"
    assert _sha(source / "learning.db") == source_owner_hash
    assert _sha(target / "learning" / "images" / "a.png") == image_hash
    with sqlite3.connect(target / "learning.db") as db:
        owners = dict(db.execute("SELECT id, owner_id FROM learning_tasks"))
        assert owners == {"a-task": "usr-x", "b-task": "usr-y"}
        assert db.execute("SELECT COUNT(*) FROM learning_ai_messages").fetchone()[0] == 2
    with sqlite3.connect(target / "exams.db") as db:
        assert dict(db.execute("SELECT id, owner_id FROM exam_bank_questions")) == {
            "a-exam": "usr-x",
            "b-exam": "usr-y",
        }


def test_candidate_mapping_cannot_be_migrated(tmp_path: Path) -> None:
    settings, source = _source_tree(tmp_path)
    with sqlite3.connect(settings.cloud_auth_db_path) as db:
        db.execute(
            "UPDATE legacy_identity_links SET status = 'candidate', "
            "proof_method = '', proof_hash = '', confirmed_at = NULL "
            "WHERE legacy_user_id = 'legacy-a'"
        )
    store = initialize_cloud_auth(settings)
    assert store is not None
    service = LegacyDataMigrationService(settings, store)

    with pytest.raises(LegacyDataMigrationError):
        service.create_batch(
            source_root=source,
            target_root=tmp_path / "target",
            source_scope="desktop:test-device",
        )


def test_partial_database_failure_requires_and_restores_from_snapshot(
    tmp_path: Path,
) -> None:
    service, source = _service(tmp_path)
    target = tmp_path / "target-data"
    batch = service.create_batch(
        source_root=source,
        target_root=target,
        source_scope="desktop:test-device",
    )
    db = sqlite3.connect(target / "exams.db")
    try:
        db.execute(
            """
            CREATE TRIGGER fail_owner_update
            BEFORE UPDATE OF owner_id ON exam_bank_questions
            BEGIN
                SELECT RAISE(ABORT, 'forced migration failure');
            END
            """
        )
        db.commit()
    finally:
        db.close()

    with pytest.raises(LegacyDataMigrationError):
        service.execute_batch(batch["batch_id"])
    status = service.batch_status(batch["batch_id"])
    assert status["status"] == "partially_completed"

    rollback = service.rollback_batch(batch["batch_id"])
    assert rollback["status"] == "rolled_back"
    with sqlite3.connect(target / "learning.db") as db:
        assert dict(db.execute("SELECT id, owner_id FROM learning_tasks")) == {
            "a-task": "legacy-a",
            "b-task": "legacy-b",
        }


def test_source_change_after_batch_creation_blocks_execution(
    tmp_path: Path,
) -> None:
    service, source = _service(tmp_path)
    target = tmp_path / "target-data"
    batch = service.create_batch(
        source_root=source,
        target_root=target,
        source_scope="desktop:test-device",
    )
    with sqlite3.connect(source / "learning.db") as db:
        db.execute(
            "INSERT INTO learning_tasks VALUES ('new', 'legacy-a', 'new')"
        )

    with pytest.raises(LegacyDataMigrationError) as changed:
        service.execute_batch(batch["batch_id"])
    assert changed.value.code == "migration_source_changed"


def test_target_change_after_batch_creation_blocks_execution(
    tmp_path: Path,
) -> None:
    service, source = _service(tmp_path)
    target = tmp_path / "target-data"
    batch = service.create_batch(
        source_root=source,
        target_root=target,
        source_scope="desktop:test-device",
    )
    with sqlite3.connect(target / "learning.db") as db:
        db.execute("INSERT INTO learning_tasks VALUES ('extra', 'legacy-a', 'extra')")

    with pytest.raises(LegacyDataMigrationError) as changed:
        service.execute_batch(batch["batch_id"])
    assert changed.value.code == "migration_target_changed"


def test_resume_after_database_commit_before_step_ledger_update(
    tmp_path: Path,
) -> None:
    service, source = _service(tmp_path)
    target = tmp_path / "target-data"
    batch = service.create_batch(
        source_root=source,
        target_root=target,
        source_scope="desktop:test-device",
    )
    db = sqlite3.connect(target / "learning.db")
    try:
        db.execute("UPDATE learning_tasks SET owner_id = 'usr-x' WHERE owner_id='legacy-a'")
        db.execute("UPDATE learning_tasks SET owner_id = 'usr-y' WHERE owner_id='legacy-b'")
        db.execute(
            "UPDATE learning_ai_conversations SET owner_id = 'usr-x' "
            "WHERE owner_id='legacy-a'"
        )
        db.execute(
            "UPDATE learning_ai_conversations SET owner_id = 'usr-y' "
            "WHERE owner_id='legacy-b'"
        )
        db.execute(
            "UPDATE learning_ai_messages SET owner_id = 'usr-x' WHERE owner_id='legacy-a'"
        )
        db.execute(
            "UPDATE learning_ai_messages SET owner_id = 'usr-y' WHERE owner_id='legacy-b'"
        )
        db.execute(
            "UPDATE learning_questions SET owner_id = 'usr-x' WHERE owner_id='legacy-a'"
        )
        db.commit()
    finally:
        db.close()

    result = service.execute_batch(batch["batch_id"])

    assert result["status"] == "completed"
    assert service.verify_batch(batch["batch_id"])["status"] == "passed"


def test_verification_detects_record_assigned_to_wrong_cloud_user(
    tmp_path: Path,
) -> None:
    service, source = _service(tmp_path)
    target = tmp_path / "target-data"
    batch = service.create_batch(
        source_root=source,
        target_root=target,
        source_scope="desktop:test-device",
    )
    service.execute_batch(batch["batch_id"])
    with sqlite3.connect(target / "learning.db") as db:
        db.execute(
            "UPDATE learning_tasks SET owner_id = 'usr-wrong' WHERE id = 'a-task'"
        )

    report = service.verify_batch(batch["batch_id"])

    assert report["status"] == "failed"
    assert any("a-task" in issue or "usr-x" in issue for issue in report["issues"])


def test_batch_rejects_merging_two_legacy_accounts_into_one_cloud_user(
    tmp_path: Path,
) -> None:
    settings, source = _source_tree(tmp_path)
    with sqlite3.connect(settings.cloud_auth_db_path) as db:
        db.execute(
            "UPDATE legacy_identity_links SET cloud_user_id = 'usr-x' "
            "WHERE legacy_user_id = 'legacy-b'"
        )
    store = initialize_cloud_auth(settings)
    assert store is not None
    service = LegacyDataMigrationService(settings, store)

    with pytest.raises(LegacyDataMigrationError) as conflict:
        service.create_batch(
            source_root=source,
            target_root=tmp_path / "target",
            source_scope="desktop:test-device",
        )
    assert conflict.value.code == "legacy_account_merge_conflict"


def test_file_copy_failure_keeps_source_and_creates_no_batch(
    tmp_path: Path,
    monkeypatch,
) -> None:
    settings, source = _source_tree(tmp_path)
    store = initialize_cloud_auth(settings)
    assert store is not None
    service = LegacyDataMigrationService(settings, store)
    source_hash = _sha(source / "learning.db")

    def fail_copy(*_args, **_kwargs):
        raise OSError("forced file copy failure")

    monkeypatch.setattr(
        "app.auth.legacy_data_migration.shutil.copytree",
        fail_copy,
    )

    with pytest.raises(OSError):
        service.create_batch(
            source_root=source,
            target_root=tmp_path / "target",
            source_scope="desktop:test-device",
        )

    assert _sha(source / "learning.db") == source_hash
    with sqlite3.connect(settings.cloud_auth_db_path) as db:
        assert db.execute(
            "SELECT COUNT(*) FROM legacy_data_migration_batches"
        ).fetchone()[0] == 0
