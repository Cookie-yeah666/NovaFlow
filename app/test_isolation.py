from __future__ import annotations

import builtins
import inspect
import io
import os
import shutil
import sqlite3
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse


class IsolationViolation(RuntimeError):
    pass


def _caller_context() -> str:
    frame = inspect.currentframe()
    try:
        while frame is not None:
            module = str(frame.f_globals.get("__name__", ""))
            if module != __name__:
                return f"{module}:{frame.f_code.co_name}:{frame.f_lineno}"
            frame = frame.f_back
    finally:
        del frame
    return "unknown"


def _coerce_path(path: Path | str | bytes | os.PathLike[str]) -> Path:
    if isinstance(path, bytes):
        path = os.fsdecode(path)
    return Path(path).expanduser()


def _resolve(path: Path | str | bytes | os.PathLike[str]) -> Path:
    candidate = _coerce_path(path)
    try:
        return candidate.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise IsolationViolation(
            f"无法安全解析测试路径：{candidate}；调用位置 {_caller_context()}"
        ) from exc


def _norm(path: Path) -> str:
    return os.path.normcase(str(path))


def _is_within(path: Path, root: Path) -> bool:
    candidate = _norm(path)
    ancestor = _norm(root)
    return candidate == ancestor or candidate.startswith(ancestor + os.sep)


class IsolationGuard:
    def __init__(
        self,
        *,
        formal_data_root: Path,
        allowed_test_roots: tuple[Path, ...],
        test_mode: bool,
    ) -> None:
        self.formal_data_root = Path(formal_data_root).resolve(strict=False)
        self.allowed_test_roots = tuple(
            Path(root).resolve(strict=False) for root in allowed_test_roots
        )
        self.test_mode = bool(test_mode)

    @classmethod
    def from_environment(cls) -> "IsolationGuard":
        test_mode = os.environ.get("STUDYFORGE_TEST_MODE") == "1"
        formal = Path(
            os.environ.get(
                "STUDYFORGE_FORMAL_DATA_ROOT",
                str(Path.cwd() / "studyforge_data"),
            )
        )
        allowed_value = os.environ.get("STUDYFORGE_TEST_ROOT", "")
        allowed = (
            tuple(
                Path(value) for value in allowed_value.split(os.pathsep) if value
            )
            if allowed_value
            else ()
        )
        return cls(
            formal_data_root=formal,
            allowed_test_roots=allowed,
            test_mode=test_mode,
        )

    def assert_safe_path(self, path: Path | str, operation: str) -> Path:
        target = _resolve(path)
        if not self.test_mode:
            return target
        caller = _caller_context()
        if not self.allowed_test_roots:
            raise IsolationViolation(
                f"测试数据根目录未配置；已阻断 {operation}：{target}；"
                f"调用位置 {caller}"
            )
        if _is_within(target, self.formal_data_root):
            raise IsolationViolation(
                f"测试禁止访问正式数据目录；已阻断 {operation}：{target}；"
                f"调用位置 {caller}"
            )
        if not any(_is_within(target, root) for root in self.allowed_test_roots):
            raise IsolationViolation(
                f"测试路径不在允许的临时根目录内；已阻断 {operation}：{target}；"
                f"调用位置 {caller}"
            )
        return target

    def assert_not_formal_path(self, path: Path | str, operation: str) -> Path:
        target = _resolve(path)
        if self.test_mode and _is_within(target, self.formal_data_root):
            raise IsolationViolation(
                f"测试禁止访问正式数据路径；已阻断 {operation}：{target}；"
                f"调用位置 {_caller_context()}"
            )
        return target

    @staticmethod
    def _sqlite_path(database: Any) -> Path | None:
        if isinstance(database, bytes):
            database = os.fsdecode(database)
        if not isinstance(database, (str, os.PathLike)):
            raise IsolationViolation(f"无法识别 SQLite 目标：{database!r}")
        value = os.fspath(database)
        if value in {"", ":memory:", "file::memory:", "file::memory:?cache=shared"}:
            return None
        if value.startswith("file:"):
            parsed = urlparse(value)
            query = dict(
                part.split("=", 1)
                for part in parsed.query.split("&")
                if "=" in part
            )
            if query.get("mode") == "memory":
                return None
            if parsed.netloc == "" and parsed.path in {"", ":memory:"}:
                return None
            raw_path = unquote(parsed.path or parsed.netloc)
            if os.name == "nt" and raw_path.startswith("/") and len(raw_path) > 2:
                if raw_path[2] == ":":
                    raw_path = raw_path[1:]
        else:
            raw_path = value
        return Path(raw_path)

    def assert_sqlite_database(self, database: Any, operation: str) -> None:
        path = self._sqlite_path(database)
        if path is not None:
            self.assert_safe_path(path, operation)

    def sqlite_connect(self, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        if args:
            self.assert_sqlite_database(args[0], "sqlite3.connect")
        return sqlite3.connect(*args, **kwargs)

    def rmtree(self, path: Path | str, *args: Any, **kwargs: Any) -> None:
        self.assert_not_formal_path(path, "shutil.rmtree")
        shutil.rmtree(path, *args, **kwargs)


_installed = False
_active_guard: IsolationGuard | None = None


def install_process_guards(guard: IsolationGuard) -> None:
    global _active_guard, _installed
    if not guard.test_mode:
        return
    if _installed:
        _active_guard = guard
        return
    _active_guard = guard
    original_connect = sqlite3.connect
    original_open = builtins.open
    original_io_open = io.open
    original_os_open = os.open
    original_os_mkdir = os.mkdir
    original_os_makedirs = os.makedirs
    original_os_rmdir = os.rmdir
    original_remove = os.remove
    original_unlink = os.unlink
    original_rename = os.rename
    original_replace = os.replace
    original_os_chmod = os.chmod
    original_os_utime = os.utime
    original_os_truncate = os.truncate
    original_path_mkdir = Path.mkdir
    original_path_unlink = Path.unlink
    original_path_rmdir = Path.rmdir
    original_rmtree = shutil.rmtree
    original_copyfile = shutil.copyfile
    original_copyfileobj = shutil.copyfileobj
    original_copy = shutil.copy
    original_copy2 = shutil.copy2
    original_move = shutil.move
    original_copytree = shutil.copytree

    def guarded_connect(database: Any, *args: Any, **kwargs: Any):
        _require_active_guard().assert_sqlite_database(database, "sqlite3.connect")
        return original_connect(database, *args, **kwargs)

    def guarded_builtin_open(file: Any, mode: str = "r", *args: Any, **kwargs: Any):
        if isinstance(file, (str, bytes, os.PathLike)):
            _require_active_guard().assert_not_formal_path(file, f"open({mode})")
        return original_open(file, mode, *args, **kwargs)

    def guarded_io_open(file: Any, mode: str = "r", *args: Any, **kwargs: Any):
        if isinstance(file, (str, bytes, os.PathLike)):
            _require_active_guard().assert_not_formal_path(file, f"io.open({mode})")
        return original_io_open(file, mode, *args, **kwargs)

    def guarded_os_open(path: Any, flags: int, *args: Any, **kwargs: Any):
        _require_active_guard().assert_not_formal_path(path, "os.open")
        return original_os_open(path, flags, *args, **kwargs)

    def guarded_os_mkdir(path: Any, *args: Any, **kwargs: Any):
        _require_active_guard().assert_not_formal_path(path, "os.mkdir")
        return original_os_mkdir(path, *args, **kwargs)

    def guarded_os_makedirs(path: Any, *args: Any, **kwargs: Any):
        _require_active_guard().assert_not_formal_path(path, "os.makedirs")
        return original_os_makedirs(path, *args, **kwargs)

    def guarded_os_rmdir(path: Any, *args: Any, **kwargs: Any):
        _require_active_guard().assert_not_formal_path(path, "os.rmdir")
        return original_os_rmdir(path, *args, **kwargs)

    def guarded_unlink(path: Any, *args: Any, **kwargs: Any):
        _require_active_guard().assert_not_formal_path(path, "unlink")
        return original_unlink(path, *args, **kwargs)

    def guarded_remove(path: Any, *args: Any, **kwargs: Any):
        _require_active_guard().assert_not_formal_path(path, "remove")
        return original_remove(path, *args, **kwargs)

    def guarded_rename(source: Any, destination: Any, *args: Any, **kwargs: Any):
        active = _require_active_guard()
        active.assert_not_formal_path(source, "rename-source")
        active.assert_not_formal_path(destination, "rename-destination")
        return original_rename(source, destination, *args, **kwargs)

    def guarded_replace(source: Any, destination: Any, *args: Any, **kwargs: Any):
        active = _require_active_guard()
        active.assert_not_formal_path(source, "replace-source")
        active.assert_not_formal_path(destination, "replace-destination")
        return original_replace(source, destination, *args, **kwargs)

    def guarded_chmod(path: Any, *args: Any, **kwargs: Any):
        _require_active_guard().assert_not_formal_path(path, "os.chmod")
        return original_os_chmod(path, *args, **kwargs)

    def guarded_utime(path: Any, *args: Any, **kwargs: Any):
        _require_active_guard().assert_not_formal_path(path, "os.utime")
        return original_os_utime(path, *args, **kwargs)

    def guarded_truncate(path: Any, *args: Any, **kwargs: Any):
        _require_active_guard().assert_not_formal_path(path, "os.truncate")
        return original_os_truncate(path, *args, **kwargs)

    def guarded_path_mkdir(self: Path, *args: Any, **kwargs: Any):
        _require_active_guard().assert_not_formal_path(self, "Path.mkdir")
        return original_path_mkdir(self, *args, **kwargs)

    def guarded_path_unlink(self: Path, *args: Any, **kwargs: Any):
        _require_active_guard().assert_not_formal_path(self, "Path.unlink")
        return original_path_unlink(self, *args, **kwargs)

    def guarded_path_rmdir(self: Path, *args: Any, **kwargs: Any):
        _require_active_guard().assert_not_formal_path(self, "Path.rmdir")
        return original_path_rmdir(self, *args, **kwargs)

    def guarded_rmtree(path: Any, *args: Any, **kwargs: Any):
        _require_active_guard().assert_not_formal_path(path, "shutil.rmtree")
        return original_rmtree(path, *args, **kwargs)

    def guarded_copyfile(source: Any, destination: Any, *args: Any, **kwargs: Any):
        active = _require_active_guard()
        active.assert_not_formal_path(source, "shutil.copyfile-source")
        active.assert_not_formal_path(destination, "shutil.copyfile-destination")
        return original_copyfile(source, destination, *args, **kwargs)

    def guarded_copyfileobj(source: Any, destination: Any, *args: Any, **kwargs: Any):
        active = _require_active_guard()
        if isinstance(source, (str, bytes, os.PathLike)):
            active.assert_not_formal_path(source, "shutil.copyfileobj-source")
        if isinstance(destination, (str, bytes, os.PathLike)):
            active.assert_not_formal_path(destination, "shutil.copyfileobj-destination")
        return original_copyfileobj(source, destination, *args, **kwargs)

    def guarded_copy(source: Any, destination: Any, *args: Any, **kwargs: Any):
        active = _require_active_guard()
        active.assert_not_formal_path(source, "shutil.copy-source")
        active.assert_not_formal_path(destination, "shutil.copy-destination")
        return original_copy(source, destination, *args, **kwargs)

    def guarded_copy2(source: Any, destination: Any, *args: Any, **kwargs: Any):
        active = _require_active_guard()
        active.assert_not_formal_path(source, "shutil.copy2-source")
        active.assert_not_formal_path(destination, "shutil.copy2")
        return original_copy2(source, destination, *args, **kwargs)

    def guarded_move(source: Any, destination: Any, *args: Any, **kwargs: Any):
        active = _require_active_guard()
        active.assert_not_formal_path(source, "shutil.move-source")
        active.assert_not_formal_path(destination, "shutil.move-destination")
        return original_move(source, destination, *args, **kwargs)

    def guarded_copytree(source: Any, destination: Any, *args: Any, **kwargs: Any):
        active = _require_active_guard()
        active.assert_not_formal_path(source, "shutil.copytree-source")
        active.assert_not_formal_path(destination, "shutil.copytree")
        return original_copytree(source, destination, *args, **kwargs)

    sqlite3.connect = guarded_connect
    builtins.open = guarded_builtin_open
    io.open = guarded_io_open
    os.open = guarded_os_open
    os.mkdir = guarded_os_mkdir
    os.makedirs = guarded_os_makedirs
    os.rmdir = guarded_os_rmdir
    os.remove = guarded_remove
    os.unlink = guarded_unlink
    os.rename = guarded_rename
    os.replace = guarded_replace
    os.chmod = guarded_chmod
    os.utime = guarded_utime
    os.truncate = guarded_truncate
    Path.mkdir = guarded_path_mkdir
    Path.unlink = guarded_path_unlink
    Path.rmdir = guarded_path_rmdir
    shutil.rmtree = guarded_rmtree
    shutil.copyfile = guarded_copyfile
    shutil.copyfileobj = guarded_copyfileobj
    shutil.copy = guarded_copy
    shutil.copy2 = guarded_copy2
    shutil.move = guarded_move
    shutil.copytree = guarded_copytree
    _installed = True


def _require_active_guard() -> IsolationGuard:
    if _active_guard is None:
        raise IsolationViolation("测试隔离保护未初始化")
    return _active_guard
