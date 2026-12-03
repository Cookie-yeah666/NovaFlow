from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from app.config import Settings
import app.test_isolation as isolation_module
from app.test_isolation import IsolationGuard, IsolationViolation


def _guard(tmp_path: Path) -> tuple[IsolationGuard, Path, Path]:
    formal = tmp_path / "NovaFlow" / "studyforge_data"
    allowed = tmp_path / "pytest-temp"
    formal.mkdir(parents=True)
    allowed.mkdir()
    return (
        IsolationGuard(
            formal_data_root=formal,
            allowed_test_roots=(allowed,),
            test_mode=True,
        ),
        formal,
        allowed,
    )


@pytest.mark.parametrize(
    "database_name",
    [
        "learning.db",
        "literature.db",
        "agent.db",
        "sync.db",
        "cloud_auth.db",
    ],
)
def test_formal_database_connections_are_blocked(
    tmp_path: Path,
    database_name: str,
) -> None:
    guard, formal, _allowed = _guard(tmp_path)

    with pytest.raises(IsolationViolation):
        guard.assert_sqlite_database(formal / database_name, "test")


def test_migration_backup_and_cleanup_paths_are_blocked(
    tmp_path: Path,
) -> None:
    guard, formal, _allowed = _guard(tmp_path)

    for operation in ("migration", "backup", "restore", "cleanup", "teardown"):
        with pytest.raises(IsolationViolation):
            guard.assert_safe_path(formal, operation)


def test_allowed_test_directory_remains_writable(tmp_path: Path) -> None:
    guard, _formal, allowed = _guard(tmp_path)
    database = allowed / "learning.db"
    guard.assert_sqlite_database(database, "test")

    connection = guard.sqlite_connect(database)
    try:
        connection.execute("CREATE TABLE data(value TEXT)")
        connection.execute("INSERT INTO data VALUES ('ok')")
        connection.commit()
    finally:
        connection.close()
    assert database.is_file()


def test_parent_segments_cannot_escape_allowed_root(tmp_path: Path) -> None:
    guard, formal, allowed = _guard(tmp_path)

    with pytest.raises(IsolationViolation):
        guard.assert_safe_path(
            allowed / ".." / "NovaFlow" / "studyforge_data" / "learning.db",
            "escape",
        )
    assert formal.is_dir()


def test_symlink_to_formal_directory_is_blocked(tmp_path: Path) -> None:
    if os.name != "nt":
        pytest.skip("Windows reparse-point regression")
    guard, formal, allowed = _guard(tmp_path)
    link = allowed / "formal-link"
    try:
        os.symlink(formal, link, target_is_directory=True)
    except OSError:
        pytest.skip("symlink creation is not available")

    with pytest.raises(IsolationViolation):
        guard.assert_safe_path(link / "learning.db", "symlink")


def test_case_variation_and_nonexistent_paths_cannot_bypass_guard(
    tmp_path: Path,
) -> None:
    guard, formal, _allowed = _guard(tmp_path)
    altered = Path(str(formal).swapcase()) / "not-created.db"

    with pytest.raises(IsolationViolation):
        guard.assert_safe_path(altered, "case")


def test_missing_test_root_does_not_fallback_to_formal_directory(
    tmp_path: Path,
    monkeypatch,
) -> None:
    formal = tmp_path / "studyforge_data"
    formal.mkdir()
    monkeypatch.delenv("STUDYFORGE_TEST_ROOT", raising=False)
    guard = IsolationGuard(
        formal_data_root=formal,
        allowed_test_roots=(),
        test_mode=True,
    )

    with pytest.raises(IsolationViolation, match="未配置"):
        guard.assert_safe_path(formal / "learning.db", "missing-root")


def test_guarded_rmtree_cannot_delete_formal_directory(tmp_path: Path) -> None:
    guard, formal, allowed = _guard(tmp_path)
    disposable = allowed / "disposable"
    disposable.mkdir()

    with pytest.raises(IsolationViolation):
        guard.rmtree(formal)
    guard.rmtree(disposable)
    assert not disposable.exists()


def test_sqlite_guard_is_installed_only_in_test_mode(
    tmp_path: Path,
) -> None:
    _guard_instance, formal, _allowed = _guard(tmp_path)
    disabled = IsolationGuard(
        formal_data_root=formal,
        allowed_test_roots=(),
        test_mode=False,
    )
    database = tmp_path / "outside-test.db"

    disabled.assert_sqlite_database(database, "non-test")
    connection = disabled.sqlite_connect(database)
    connection.close()
    assert database.is_file()

    with sqlite3.connect(":memory:") as memory:
        assert memory.execute("SELECT 1").fetchone()[0] == 1


def test_process_guard_can_be_rebased_after_pytest_loads(
    tmp_path: Path,
    monkeypatch,
) -> None:
    allowed = tmp_path / "rebased"
    allowed.mkdir()
    guard = IsolationGuard(
        formal_data_root=tmp_path / "formal",
        allowed_test_roots=(allowed,),
        test_mode=True,
    )
    monkeypatch.setattr(isolation_module, "_active_guard", None)

    isolation_module.install_process_guards(guard)

    assert isolation_module._require_active_guard() is guard


def test_test_settings_stay_below_configured_test_root() -> None:
    test_roots = tuple(
        Path(value).resolve()
        for value in os.environ["STUDYFORGE_TEST_ROOT"].split(os.pathsep)
        if value
    )

    settings = Settings(_env_file=None)

    for path in (
        settings.data_dir,
        settings.cloud_auth_control_db_path,
        settings.runtime_install_dir,
    ):
        resolved = path.resolve(strict=False)
        assert any(
            resolved == root or root in resolved.parents for root in test_roots
        ), path


def test_missing_data_dir_in_test_mode_fails_closed(
    monkeypatch,
) -> None:
    monkeypatch.delenv("STUDYFORGE_DATA_DIR", raising=False)

    with pytest.raises(IsolationViolation, match="正式数据"):
        Settings(_env_file=None)


@pytest.mark.parametrize("field", ["data_dir", "cloud_auth_control_db"])
def test_settings_reject_formal_paths_before_creating_directories(
    tmp_path: Path,
    monkeypatch,
    field: str,
) -> None:
    formal = (tmp_path / "formal" / "studyforge_data").resolve()
    allowed = (tmp_path / "allowed").resolve()
    formal.mkdir(parents=True)
    allowed.mkdir()
    monkeypatch.setenv("STUDYFORGE_TEST_MODE", "1")
    monkeypatch.setenv("STUDYFORGE_TEST_ROOT", str(allowed))
    monkeypatch.setenv("STUDYFORGE_FORMAL_DATA_ROOT", str(formal))

    values = {"data_dir": allowed / "data"}
    values[field] = formal
    with pytest.raises(IsolationViolation, match="正式数据"):
        Settings(**values)


def _run_unguarded_python_child(
    tmp_path: Path,
    source: str,
) -> subprocess.CompletedProcess[str]:
    formal = (tmp_path / "formal" / "studyforge_data").resolve()
    allowed = (tmp_path / "allowed").resolve()
    formal.mkdir(parents=True)
    allowed.mkdir()
    env = {
        **os.environ,
        "STUDYFORGE_TEST_MODE": "1",
        "STUDYFORGE_TEST_ROOT": str(allowed),
        "STUDYFORGE_FORMAL_DATA_ROOT": str(formal),
    }
    return subprocess.run(
        [sys.executable, "-c", textwrap.dedent(source), str(formal)],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )


def test_fresh_python_child_blocks_formal_database_before_sqlite_opens(
    tmp_path: Path,
) -> None:
    completed = _run_unguarded_python_child(
        tmp_path,
        """
        import sqlite3, sys
        from pathlib import Path
        try:
            sqlite3.connect(Path(sys.argv[1]) / "learning.db").close()
        except Exception as exc:
            print(type(exc).__name__, exc)
            raise SystemExit(17)
        raise SystemExit(0)
        """,
    )

    assert completed.returncode == 17, completed.stderr
    assert "IsolationViolation" in completed.stdout


@pytest.mark.parametrize(
    ("operation", "source"),
    [
        (
            "copy",
            """
            import shutil, sys
            from pathlib import Path
            try:
                shutil.copyfile(Path(sys.argv[2]), Path(sys.argv[1]) / "copy.db")
            except Exception as exc:
                print(type(exc).__name__, exc)
                raise SystemExit(17)
            raise SystemExit(0)
            """,
        ),
        (
            "mkdir",
            """
            import sys
            from pathlib import Path
            try:
                (Path(sys.argv[1]) / "new-directory").mkdir()
            except Exception as exc:
                print(type(exc).__name__, exc)
                raise SystemExit(17)
            raise SystemExit(0)
            """,
        ),
        (
            "unlink",
            """
            import sys
            from pathlib import Path
            try:
                (Path(sys.argv[1]) / "accident.db-wal").unlink(missing_ok=True)
            except Exception as exc:
                print(type(exc).__name__, exc)
                raise SystemExit(17)
            raise SystemExit(0)
            """,
        ),
    ],
)
def test_fresh_python_child_blocks_file_mutations_in_formal_directory(
    tmp_path: Path,
    operation: str,
    source: str,
) -> None:
    formal = tmp_path / "formal" / "studyforge_data"
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    source_file = allowed / "allowed-source.db"
    source_file.write_bytes(b"test database placeholder")
    args = [
        sys.executable,
        "-c",
        textwrap.dedent(source),
    ]
    env = {
        **os.environ,
        "STUDYFORGE_TEST_MODE": "1",
        "STUDYFORGE_TEST_ROOT": str((tmp_path / "allowed").resolve()),
        "STUDYFORGE_FORMAL_DATA_ROOT": str(formal.resolve()),
    }
    formal.mkdir(parents=True)
    completed = subprocess.run(
        args + [str(formal), str(source_file)],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )

    assert completed.returncode == 17, (operation, completed.stderr)
    assert "IsolationViolation" in completed.stdout, operation
