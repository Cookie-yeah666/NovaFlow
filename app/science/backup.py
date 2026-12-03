from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from app.config import get_settings


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _database_sources() -> dict[str, Path]:
    settings = get_settings()
    sources = {
        "learning.db": settings.learning_db_path,
        "exams.db": settings.exams_db_path,
        "library.db": settings.library_db_path,
        "auth.db": settings.auth_db_path,
    }
    if settings.cloud_auth_enabled:
        sources["cloud_auth.db"] = settings.cloud_auth_db_path
    return sources


def _directory_sources() -> dict[str, Path]:
    settings = get_settings()
    return {
        "science": settings.science_root,
        "library": settings.library_root,
    }


def _safe_relative(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve()
    if candidate != root and root not in candidate.parents:
        raise RuntimeError(f"备份清单包含越界路径：{relative}")
    return candidate


def create_backup(destination: Path) -> dict[str, object]:
    target = destination.expanduser().resolve()
    if target.exists() and any(target.iterdir()):
        raise FileExistsError("备份目标必须是不存在或空目录，避免覆盖已有备份")
    target.mkdir(parents=True, exist_ok=True)
    databases: dict[str, dict[str, object]] = {}
    for name, source_path in _database_sources().items():
        if not source_path.exists():
            continue
        db_target = target / name
        with sqlite3.connect(source_path) as source:
            with sqlite3.connect(db_target) as backup:
                source.backup(backup)
        with sqlite3.connect(db_target) as backup:
            integrity = backup.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"备份数据库 {name} 完整性检查失败：{integrity}")
        databases[name] = {
            "bytes": db_target.stat().st_size,
            "sha256": _sha256(db_target),
            "integrity_check": integrity,
        }

    for name, source_dir in _directory_sources().items():
        if source_dir.exists():
            shutil.copytree(source_dir, target / name)
    file_paths = [
        path
        for name in _directory_sources()
        for path in (target / name).rglob("*")
        if (target / name).exists() and path.is_file()
    ]
    science_file_paths = [
        path for path in file_paths if path.is_relative_to(target / "science")
    ] if (target / "science").exists() else []
    learning_info = databases.get("learning.db", {})
    manifest = {
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "database_bytes": int(learning_info.get("bytes") or 0),
        "database_sha256": str(learning_info.get("sha256") or ""),
        "integrity_check": str(learning_info.get("integrity_check") or ""),
        "databases": databases,
        "science_files": [
            str(path.relative_to(target)) for path in science_file_paths
        ],
        "file_hashes": {
            str(path.relative_to(target)): _sha256(path)
            for path in file_paths
        },
    }
    (target / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return manifest


def verify_backup(source: Path) -> dict[str, object]:
    root = source.expanduser().resolve()
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    databases = manifest.get("databases") or {
        "learning.db": {
            "sha256": manifest.get("database_sha256"),
            "integrity_check": manifest.get("integrity_check"),
        }
    }
    for name, values in databases.items():
        database = _safe_relative(root, name)
        if not database.exists():
            raise RuntimeError(f"备份数据库缺失：{name}")
        if _sha256(database) != values.get("sha256"):
            raise RuntimeError(f"备份数据库哈希不一致：{name}")
        with sqlite3.connect(database) as connection:
            integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"备份数据库损坏：{name}")
    for relative, expected in (manifest.get("file_hashes") or {}).items():
        path = _safe_relative(root, relative)
        if not path.exists() or _sha256(path) != expected:
            raise RuntimeError(f"备份文件缺失或哈希不一致：{relative}")
    return manifest


def restore_backup(source: Path, destination: Path) -> dict[str, object]:
    root = source.expanduser().resolve()
    manifest = verify_backup(root)
    target = destination.expanduser().resolve()
    if target.exists() and any(target.iterdir()):
        raise FileExistsError("恢复目标必须不存在或为空目录")
    target.mkdir(parents=True, exist_ok=True)
    databases = manifest.get("databases") or {"learning.db": {}}
    for name in databases:
        shutil.copy2(_safe_relative(root, name), target / name)
    for name in _directory_sources():
        source_dir = root / name
        if source_dir.exists():
            shutil.copytree(source_dir, target / name)
    learning_db = target / "learning.db"
    return {
        "restored_to": str(target),
        "created_at": manifest.get("created_at"),
        "database_bytes": learning_db.stat().st_size if learning_db.exists() else 0,
        "databases": sorted(databases),
        "files": sum(
            1
            for name in _directory_sources()
            if (target / name).exists()
            for path in (target / name).rglob("*")
            if path.is_file()
        ),
    }


_scheduler_lock = threading.Lock()
_scheduler_started = False


def _prune_backups(root: Path, retention: int) -> None:
    backups = sorted(
        [path for path in root.iterdir() if path.is_dir() and (path / "manifest.json").exists()],
        key=lambda path: path.name,
        reverse=True,
    )
    for stale in backups[max(1, retention):]:
        shutil.rmtree(stale)


def start_backup_scheduler() -> None:
    global _scheduler_started
    settings = get_settings()
    if not settings.science_auto_backup_enabled:
        return
    with _scheduler_lock:
        if _scheduler_started:
            return
        _scheduler_started = True

    def loop() -> None:
        root = settings.science_auto_backup_root
        root.mkdir(parents=True, exist_ok=True)
        interval = max(0.1, settings.science_backup_interval_hours) * 3600
        while True:
            try:
                latest = sorted(
                    path for path in root.iterdir()
                    if path.is_dir() and (path / "manifest.json").exists()
                )
                if not latest or (
                    datetime.now().timestamp()
                    - latest[-1].stat().st_mtime
                    >= interval
                ):
                    name = datetime.now().strftime("%Y%m%d-%H%M%S")
                    create_backup(root / name)
                    _prune_backups(root, settings.science_backup_retention)
            except Exception as exc:  # noqa: BLE001
                (root / "backup-errors.log").open("a", encoding="utf-8").write(
                    f"{datetime.now().isoformat()} {exc}\n"
                )
            threading.Event().wait(min(3600, interval))

    threading.Thread(
        target=loop,
        name="studyforge-science-backup",
        daemon=True,
    ).start()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Back up NovaFlow SQLite and scientific files"
    )
    parser.add_argument(
        "destination",
        type=Path,
        nargs="?",
        help="New or empty destination directory",
    )
    parser.add_argument("--retain", type=int, default=0)
    parser.add_argument("--verify", type=Path)
    parser.add_argument("--restore-to", type=Path)
    args = parser.parse_args()
    if args.verify:
        manifest = verify_backup(args.verify)
        print(f"verify-ok created_at={manifest.get('created_at')}")
        return
    if args.restore_to:
        if not args.destination:
            parser.error("恢复时必须提供备份源目录")
        result = restore_backup(args.destination, args.restore_to)
        print(json.dumps(result, ensure_ascii=False))
        return
    if not args.destination:
        parser.error("创建备份时必须提供目标目录")
    manifest = create_backup(args.destination)
    if args.retain > 0:
        _prune_backups(args.destination.parent, args.retain)
    print(
        f"backup-ok database_bytes={manifest['database_bytes']} "
        f"files={len(manifest['science_files'])} destination={args.destination}"
    )


if __name__ == "__main__":
    main()
