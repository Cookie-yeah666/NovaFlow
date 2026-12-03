from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from pathlib import Path
from typing import Any


class StorageMigrationError(ValueError):
    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class StorageMigration:
    def __init__(self, source: Path, target: Path) -> None:
        self.source = Path(source).resolve()
        self.target = Path(target).resolve()
        if not self.source.is_dir():
            raise StorageMigrationError("迁移源目录不存在")
        if self.source == self.target or self.target in self.source.parents:
            raise StorageMigrationError("迁移目标不能是源目录或源目录祖先")
        if self.target == Path(self.target.anchor):
            raise StorageMigrationError("拒绝迁移到磁盘根目录")
        self._applied = False

    def plan(self) -> dict[str, Any]:
        manifest = []
        for path in sorted(self.source.rglob("*")):
            if path.is_symlink():
                raise StorageMigrationError("迁移源不允许符号链接")
            if not path.is_file():
                continue
            relative = path.relative_to(self.source).as_posix()
            manifest.append(
                {
                    "path": relative,
                    "size": path.stat().st_size,
                    "sha256": _sha256(path),
                }
            )
        return {
            "source": str(self.source),
            "target": str(self.target),
            "file_count": len(manifest),
            "total_bytes": sum(item["size"] for item in manifest),
            "manifest": manifest,
        }

    def apply(self) -> dict[str, Any]:
        if self.target.exists():
            raise StorageMigrationError("迁移目标已存在，请选择新目录")
        plan = self.plan()
        self.target.parent.mkdir(parents=True, exist_ok=True)
        staging = self.target.parent / f".{self.target.name}.staging-{uuid.uuid4().hex}"
        try:
            shutil.copytree(self.source, staging)
            for item in plan["manifest"]:
                target_file = staging / Path(item["path"])
                if _sha256(target_file) != item["sha256"]:
                    raise StorageMigrationError(f"迁移校验失败：{item['path']}")
            marker = {
                "source": str(self.source),
                "target": str(self.target),
                "file_count": plan["file_count"],
                "total_bytes": plan["total_bytes"],
            }
            (staging / ".studyforge-migration.json").write_text(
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
        if not self._applied or not self.target.exists():
            raise StorageMigrationError("没有可回滚的迁移")
        marker_path = self.target / ".studyforge-migration.json"
        if not marker_path.is_file():
            raise StorageMigrationError("缺少迁移标记")
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        if Path(marker.get("source", "")).resolve() != self.source:
            raise StorageMigrationError("迁移标记与源目录不匹配")
        shutil.rmtree(self.target)
        self._applied = False
        return {"rolled_back": True, "source_preserved": self.source.exists()}
