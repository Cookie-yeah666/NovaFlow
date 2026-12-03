from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.auth.local_store import DEFAULT_PREFERENCES


DATA_ROOT = Path("studyforge_data")
DATABASES = ("learning.db", "exams.db", "library.db", "agent.db", "sync.db", "auth.db")
PRESERVED_LEARNING_TABLES = {
    "learning_vision_profiles",
    "learning_vision_settings",
}
USER_CONTENT_DIRECTORIES = (
    "agent_skills",
    "agent_snapshots",
    "agent_workspaces",
    "backups",
    "exam_exports",
    "learning",
    "library",
    "projects",
    "science",
    "storage_temp",
    "trash",
)


def _resolve_inside_data_root(name: str) -> Path:
    root = DATA_ROOT.resolve()
    target = (root / name).resolve()
    if target != root and root not in target.parents:
        raise RuntimeError(f"拒绝操作数据目录之外的路径：{target}")
    return target


def _table_counts(path: Path) -> list[tuple[str, int]]:
    if not path.exists():
        return []
    with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as db:
        tables = [
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        return [
            (table, int(db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]))
            for table in tables
        ]


def _backup_database(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source) as source_db, sqlite3.connect(destination) as target_db:
        source_db.backup(target_db)


def _backup_user_data() -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = Path(tempfile.gettempdir()) / f"studyforge-reset-backup-{stamp}"
    target.mkdir(parents=True, exist_ok=False)
    for name in DATABASES:
        source = DATA_ROOT / name
        if source.exists():
            _backup_database(source, target / name)
    for name in USER_CONTENT_DIRECTORIES:
        source = DATA_ROOT / name
        if source.exists():
            shutil.copytree(source, target / name)
    return target


def _clear_tables(path: Path) -> int:
    cleared = 0
    if not path.exists():
        return cleared
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys = OFF")
        tables = [
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        for table in tables:
            if path.name == "auth.db" and table == "local_users":
                continue
            if path.name == "learning.db" and table in PRESERVED_LEARNING_TABLES:
                continue
            if "migration" in table.lower():
                continue
            db.execute(f'DELETE FROM "{table}"')
            cleared += 1
        if path.name == "auth.db":
            db.execute(
                "UPDATE local_users SET preferences_json = ?",
                (json.dumps(DEFAULT_PREFERENCES, ensure_ascii=False),),
            )
        db.commit()
        db.execute("VACUUM")
    db.close()
    for suffix in ("-wal", "-shm"):
        sidecar = path.with_name(path.name + suffix)
        if sidecar.exists():
            try:
                sidecar.unlink()
            except PermissionError:
                # A just-closed SQLite handle may take a moment to release on Windows.
                pass
    return cleared


def _clear_directory(path: Path) -> int:
    if not path.exists():
        return 0
    removed = 0
    for child in path.iterdir():
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
        removed += 1
    return removed


def main() -> None:
    parser = argparse.ArgumentParser(
        description="将 StudyForge 用户内容恢复为干净状态，保留账号和真实模型配置。",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="先备份，再实际清理；不指定时只预览。",
    )
    args = parser.parse_args()
    root = DATA_ROOT.resolve()
    if not root.exists():
        raise SystemExit(f"找不到数据目录：{root}")

    print(f"数据目录：{root}")
    for name in DATABASES:
        path = DATA_ROOT / name
        counts = _table_counts(path)
        if not counts:
            continue
        print(f"\n{name}")
        for table, count in counts:
            marker = ""
            if name == "auth.db" and table == "local_users":
                marker = " [保留账号并重置偏好]"
            elif name == "learning.db" and table in PRESERVED_LEARNING_TABLES:
                marker = " [保留真实模型配置]"
            elif "migration" in table.lower():
                marker = " [保留迁移记录]"
            print(f"  {table}: {count}{marker}")

    for name in USER_CONTENT_DIRECTORIES:
        path = DATA_ROOT / name
        count = sum(1 for _ in path.rglob("*")) if path.exists() else 0
        print(f"{name}: {count} 个文件/目录项")

    if not args.apply:
        print("\n当前为预览模式。停止服务后使用 --apply 执行。")
        return

    backup = _backup_user_data()
    print(f"\n已备份到：{backup}")
    for name in DATABASES:
        _clear_tables(DATA_ROOT / name)
    for name in USER_CONTENT_DIRECTORIES:
        _clear_directory(_resolve_inside_data_root(name))
    print("用户课程、任务、考试、错题、资料、科研、Agent 与同步数据已清空。")
    print("登录账号和 learning_vision_profiles 中的真实模型配置已保留。")


if __name__ == "__main__":
    main()
