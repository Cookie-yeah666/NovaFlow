from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class DatabaseMigrationError(RuntimeError):
    pass


class UserDataRelocationError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sqlite_integrity(path: Path) -> str:
    connection: sqlite3.Connection | None = None
    try:
        connection = sqlite3.connect(path)
        result = connection.execute("PRAGMA quick_check").fetchone()
    except sqlite3.DatabaseError as exc:
        raise DatabaseMigrationError(f"SQLite 完整性检查失败：{exc}") from exc
    finally:
        if connection is not None:
            connection.close()
    value = str(result[0] if result else "")
    if value.lower() != "ok":
        raise DatabaseMigrationError(f"SQLite quick_check 失败：{value}")
    return "ok"


class DatabaseMigration:
    def __init__(self, database: Path, checkpoint_dir: Path) -> None:
        self.database = Path(database).resolve()
        self.checkpoint_dir = Path(checkpoint_dir).resolve()

    def checkpoint(self) -> Path:
        if not self.database.is_file():
            raise DatabaseMigrationError("数据库不存在")
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        target = self.checkpoint_dir / (
            f"{self.database.stem}-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.db"
        )
        source = sqlite3.connect(self.database, timeout=10)
        destination = sqlite3.connect(target, timeout=10)
        try:
            source.backup(destination)
            destination.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            destination.commit()
        except sqlite3.DatabaseError as exc:
            target.unlink(missing_ok=True)
            raise DatabaseMigrationError(f"创建数据库恢复点失败：{exc}") from exc
        finally:
            source.close()
            destination.close()
        _sqlite_integrity(target)
        return target

    def _restore(self, checkpoint: Path) -> None:
        for suffix in ("-wal", "-shm"):
            Path(str(self.database) + suffix).unlink(missing_ok=True)
        source = sqlite3.connect(checkpoint, timeout=10)
        destination = sqlite3.connect(self.database, timeout=10)
        try:
            source.backup(destination)
            destination.commit()
        finally:
            source.close()
            destination.close()

    def migrate(self, target_version: int, migrations: list[tuple[int, str]]) -> dict[str, Any]:
        if not self.database.is_file():
            raise DatabaseMigrationError("数据库不存在")
        checkpoint = self.checkpoint()
        connection = sqlite3.connect(self.database, timeout=10, isolation_level=None)
        connection.execute("PRAGMA busy_timeout = 10000")
        try:
            connection.execute("BEGIN IMMEDIATE")
            current = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if int(target_version) < current:
                raise DatabaseMigrationError("目标 Schema 版本早于当前版本")
            for version, sql in sorted(migrations, key=lambda item: item[0]):
                if current < version <= int(target_version):
                    connection.execute(sql)
            connection.execute(f"PRAGMA user_version = {int(target_version)}")
            row = connection.execute("PRAGMA quick_check").fetchone()
            if not row or str(row[0]).lower() != "ok":
                raise DatabaseMigrationError("迁移后完整性检查失败")
            connection.execute("COMMIT")
        except Exception as exc:
            try:
                connection.execute("ROLLBACK")
            except sqlite3.DatabaseError:
                pass
            connection.close()
            connection = None
            self._restore(checkpoint)
            _sqlite_integrity(self.database)
            if isinstance(exc, DatabaseMigrationError):
                raise
            raise DatabaseMigrationError(f"数据库迁移失败：{exc}") from exc
        finally:
            if connection is not None:
                try:
                    connection.close()
                except sqlite3.Error:
                    pass
        return {
            "schema_version": int(target_version),
            "checkpoint": str(checkpoint),
            "integrity": _sqlite_integrity(self.database),
        }


class UserDataRelocation:
    def __init__(self, source: Path, target: Path) -> None:
        self.source = Path(source).resolve()
        self.target = Path(target).resolve()
        if not self.source.is_dir():
            raise UserDataRelocationError("用户数据源目录不存在")
        if self.source == self.target or self.target in self.source.parents:
            raise UserDataRelocationError("目标目录不能是源目录或源目录祖先")
        self._initial_plan: dict[str, Any] | None = None
        self._applied = False

    def plan(self) -> dict[str, Any]:
        manifest = []
        for path in sorted(self.source.rglob("*")):
            if path.is_symlink():
                raise UserDataRelocationError("用户数据目录不允许符号链接")
            if path.is_file():
                manifest.append(
                    {
                        "path": path.relative_to(self.source).as_posix(),
                        "size": path.stat().st_size,
                        "sha256": _sha256(path),
                    }
                )
        plan = {
            "source": str(self.source),
            "target": str(self.target),
            "file_count": len(manifest),
            "total_bytes": sum(item["size"] for item in manifest),
            "manifest": manifest,
        }
        self._initial_plan = plan
        return plan

    def apply(self) -> dict[str, Any]:
        if self.target.exists():
            raise UserDataRelocationError("目标目录已存在")
        if self._initial_plan is None:
            plan = self.plan()
        else:
            plan = self._initial_plan
            current = self.plan()
            if current["manifest"] != plan["manifest"]:
                raise UserDataRelocationError("迁移开始前源数据发生变化")
        existing = self.target
        while not existing.exists() and existing != existing.parent:
            existing = existing.parent
        free = shutil.disk_usage(existing).free
        if free < int(plan["total_bytes"]) * 2:
            raise UserDataRelocationError("目标磁盘可用空间不足")
        self.target.parent.mkdir(parents=True, exist_ok=True)
        staging = self.target.parent / f".{self.target.name}.staging-{uuid.uuid4().hex}"
        try:
            shutil.copytree(self.source, staging)
            for item in plan["manifest"]:
                copied = staging / Path(item["path"])
                if (
                    not copied.is_file()
                    or copied.stat().st_size != item["size"]
                    or _sha256(copied) != item["sha256"]
                ):
                    raise UserDataRelocationError(f"迁移校验失败：{item['path']}")
            final_source = self.plan()
            if final_source["manifest"] != plan["manifest"]:
                raise UserDataRelocationError("迁移期间源数据发生变化")
            marker = {
                "source": str(self.source),
                "target": str(self.target),
                "created_at": _now(),
                "file_count": plan["file_count"],
                "total_bytes": plan["total_bytes"],
            }
            (staging / ".studyforge-relocation.json").write_text(
                json.dumps(marker, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            staging.replace(self.target)
            self._applied = True
        except Exception:
            if staging.exists():
                shutil.rmtree(staging)
            raise
        return {
            "target": str(self.target),
            "file_count": plan["file_count"],
            "total_bytes": plan["total_bytes"],
            "source_preserved": True,
        }

    def rollback(self) -> dict[str, Any]:
        if not self.target.exists():
            raise UserDataRelocationError("没有可回滚的目标目录")
        marker_path = self.target / ".studyforge-relocation.json"
        if not marker_path.is_file():
            raise UserDataRelocationError("目标目录缺少迁移标记")
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        if Path(marker.get("source", "")).resolve() != self.source:
            raise UserDataRelocationError("迁移标记与源目录不匹配")
        shutil.rmtree(self.target)
        self._applied = False
        return {"rolled_back": True, "source_preserved": self.source.exists()}
