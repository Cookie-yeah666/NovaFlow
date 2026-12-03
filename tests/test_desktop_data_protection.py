from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.desktop.migrations import (
    DatabaseMigration,
    DatabaseMigrationError,
    UserDataRelocation,
    UserDataRelocationError,
)


def _database(path: Path) -> None:
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE items(id INTEGER PRIMARY KEY, title TEXT NOT NULL)")
        db.execute("INSERT INTO items(title) VALUES ('preserve me')")


def test_database_migration_checkpoints_and_rolls_back_failure(tmp_path) -> None:
    database = tmp_path / "learning.db"
    _database(database)
    migration = DatabaseMigration(database, tmp_path / "checkpoints")

    with pytest.raises(DatabaseMigrationError):
        migration.migrate(
            2,
            [
                (1, "CREATE TABLE passed_first(value TEXT)"),
                (2, "THIS IS NOT VALID SQL"),
            ],
        )

    with sqlite3.connect(database) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0
        assert db.execute("SELECT title FROM items").fetchone()[0] == "preserve me"
        tables = {
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    assert "passed_first" not in tables
    assert list((tmp_path / "checkpoints").glob("*.db"))


def test_database_migration_success_sets_schema_version(tmp_path) -> None:
    database = tmp_path / "learning.db"
    _database(database)
    migration = DatabaseMigration(database, tmp_path / "checkpoints")

    result = migration.migrate(
        1,
        [(1, "CREATE TABLE audit_log(id INTEGER PRIMARY KEY)")],
    )

    assert result["schema_version"] == 1
    assert result["integrity"] == "ok"
    with sqlite3.connect(database) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1


def test_database_migration_preserves_declaration_order_within_version(
    tmp_path,
) -> None:
    database = tmp_path / "ordered.db"
    _database(database)
    migration = DatabaseMigration(database, tmp_path / "checkpoints")

    result = migration.migrate(
        1,
        [
            (1, "CREATE TABLE ordered_items(id INTEGER PRIMARY KEY)"),
            (1, "CREATE INDEX idx_ordered_items_id ON ordered_items(id)"),
        ],
    )

    assert result["schema_version"] == 1
    with sqlite3.connect(database) as db:
        indexes = {
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'"
            )
        }
    assert "idx_ordered_items_id" in indexes


def test_database_migration_closes_wal_before_restoring_failed_migration(
    tmp_path,
) -> None:
    database = tmp_path / "wal-failure.db"
    setup = sqlite3.connect(database)
    try:
        db = setup
        db.execute("PRAGMA journal_mode = WAL")
        db.execute("CREATE TABLE items(id INTEGER PRIMARY KEY, title TEXT NOT NULL)")
        db.execute("INSERT INTO items(title) VALUES ('preserve me')")
        db.commit()
    finally:
        setup.close()
    migration = DatabaseMigration(database, tmp_path / "checkpoints")

    with pytest.raises(DatabaseMigrationError):
        migration.migrate(1, [(1, "THIS IS NOT VALID SQL")])

    with sqlite3.connect(database) as db:
        assert db.execute("SELECT title FROM items").fetchone()[0] == "preserve me"
        assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"


def test_user_data_relocation_verifies_source_and_preserves_both(tmp_path) -> None:
    source = tmp_path / "old-user-data"
    source.mkdir()
    (source / "learning.db").write_bytes(b"sqlite-placeholder")
    nested = source / "agent" / "workspaces"
    nested.mkdir(parents=True)
    (nested / "main.py").write_text("print('safe')", encoding="utf-8")
    target = tmp_path / "new-user-data"
    relocation = UserDataRelocation(source, target)

    plan = relocation.plan()
    assert plan["file_count"] == 2
    result = relocation.apply()

    assert result["source_preserved"] is True
    assert (target / "learning.db").read_bytes() == b"sqlite-placeholder"
    assert (target / "agent" / "workspaces" / "main.py").read_text() == "print('safe')"
    assert (source / "learning.db").exists()

    rolled_back = relocation.rollback()
    assert rolled_back["rolled_back"] is True
    assert not target.exists()
    assert source.exists()


def test_user_data_relocation_rejects_source_changed_after_plan(tmp_path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    file = source / "data.txt"
    file.write_text("before", encoding="utf-8")
    target = tmp_path / "target"
    relocation = UserDataRelocation(source, target)
    relocation.plan()
    file.write_text("changed", encoding="utf-8")

    with pytest.raises(UserDataRelocationError, match="发生变化"):
        relocation.apply()
    assert source.exists()
    assert not target.exists()


def test_windows_installer_preserves_user_data_by_default() -> None:
    root = Path(__file__).resolve().parents[1]
    script = (root / "scripts" / "desktop" / "installer.nsi").read_text(
        encoding="utf-8"
    )
    build = (root / "scripts" / "desktop" / "build_windows.ps1").read_text(
        encoding="utf-8"
    )

    assert "APPDATA" not in script
    assert "$LOCALAPPDATA\\NovaFlow\\UserData" not in script
    assert "RMDir /r \"$INSTDIR\"" in script
    assert "build_secure_candidate.py" in build
    assert "build_manifest.py" in build
