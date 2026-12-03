from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _check(path: Path) -> str:
    db = sqlite3.connect(path)
    try:
        value = str(db.execute("PRAGMA quick_check").fetchone()[0])
    finally:
        db.close()
    if value.lower() != "ok":
        raise ValueError(f"SQLite integrity check failed: {value}")
    return "ok"


def _backup(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    source_db = sqlite3.connect(source)
    target_db = sqlite3.connect(target)
    try:
        source_db.backup(target_db)
        target_db.commit()
    finally:
        target_db.close()
        source_db.close()
    _check(target)


def backup_databases(data_dir: Path, output_root: Path) -> dict[str, Any]:
    data_dir = Path(data_dir).resolve()
    output_root = Path(output_root).resolve()
    backup_id = f"backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    target_root = output_root / backup_id
    names = []
    for source in sorted(data_dir.glob("*.db")):
        if not source.is_file():
            continue
        _backup(source, target_root / source.name)
        names.append(source.name)
    manifest = {
        "backup_id": backup_id,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": str(data_dir),
        "databases": names,
    }
    target_root.mkdir(parents=True, exist_ok=True)
    (target_root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return manifest


def restore_database(
    checkpoint: Path,
    database: Path,
    safety_root: Path,
    *,
    auth_control: Any | None = None,
) -> dict[str, Any]:
    checkpoint = Path(checkpoint).resolve()
    database = Path(database).resolve()
    requires_auth_control = database.name == "cloud_auth.db"
    if requires_auth_control and auth_control is None:
        raise ValueError("cloud_auth.db 恢复必须提供 AuthControl")
    if not checkpoint.is_file():
        raise ValueError("Checkpoint does not exist")
    _check(checkpoint)
    if requires_auth_control:
        auth_control.begin_restore("cloud_auth_database_restore")
    safety_root = Path(safety_root).resolve()
    safety = safety_root / (
        f"{database.stem}-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.db"
    )
    if database.is_file():
        _backup(database, safety)
    for suffix in ("-wal", "-shm"):
        Path(str(database) + suffix).unlink(missing_ok=True)
    source = sqlite3.connect(checkpoint)
    target = sqlite3.connect(database)
    try:
        source.backup(target)
        target.commit()
    finally:
        target.close()
        source.close()
    if requires_auth_control:
        auth_control.finalize_restore(database)
    return {
        "restored": True,
        "database": str(database),
        "integrity": _check(database),
        "safety_copy": str(safety) if safety.is_file() else "",
    }
