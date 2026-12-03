from __future__ import annotations

import sqlite3
from types import SimpleNamespace

from app.desktop.backup import backup_databases, restore_database
from app.science import backup as science_backup


def _create(path, value: str) -> None:
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE data(value TEXT)")
        db.execute("INSERT INTO data(value) VALUES (?)", (value,))


def _read(path) -> str:
    with sqlite3.connect(path) as db:
        return db.execute("SELECT value FROM data").fetchone()[0]


def test_database_backup_and_restore_keep_safety_copy(tmp_path) -> None:
    data_root = tmp_path / "data"
    data_root.mkdir()
    database = data_root / "learning.db"
    _create(database, "original")
    backup_root = tmp_path / "backups"

    backup = backup_databases(data_root, backup_root)
    assert backup["databases"] == ["learning.db"]
    checkpoint = backup_root / backup["backup_id"] / "learning.db"
    assert _read(checkpoint) == "original"

    with sqlite3.connect(database) as db:
        db.execute("UPDATE data SET value = 'later'")
    restored = restore_database(checkpoint, database, tmp_path / "safety")

    assert restored["integrity"] == "ok"
    assert _read(database) == "original"
    assert _read(restored["safety_copy"]) == "later"


def test_science_backup_includes_cloud_auth_when_enabled(
    tmp_path,
    monkeypatch,
) -> None:
    settings = SimpleNamespace(
        cloud_auth_enabled=True,
        learning_db_path=tmp_path / "learning.db",
        exams_db_path=tmp_path / "exams.db",
        library_db_path=tmp_path / "library.db",
        auth_db_path=tmp_path / "auth.db",
        cloud_auth_db_path=tmp_path / "cloud_auth.db",
    )
    monkeypatch.setattr(science_backup, "get_settings", lambda: settings)

    sources = science_backup._database_sources()

    assert sources["cloud_auth.db"] == tmp_path / "cloud_auth.db"
