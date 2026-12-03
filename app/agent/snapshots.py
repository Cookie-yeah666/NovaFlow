from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.agent.workspace import IGNORED_DIRECTORIES, SENSITIVE_NAMES, WorkspaceService


EXTRA_IGNORED = {
    ".studyforge-deps",
    ".studyforge-snapshots",
    ".DS_Store",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _safe_owner(owner_id: str) -> str:
    return "".join(char if char.isalnum() or char in "._-" else "_" for char in owner_id)[:120]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class WorkspaceSnapshotService:
    """External, non-Git snapshots for command and task rollback."""

    def __init__(
        self,
        root: Path,
        workspace: WorkspaceService,
        *,
        retention_days: int = 7,
    ) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.workspace = workspace
        self.retention_days = retention_days

    def _snapshot_root(
        self,
        owner_id: str,
        workspace_id: str,
        snapshot_id: str,
    ) -> Path:
        path = (
            self.root
            / _safe_owner(owner_id)
            / workspace_id
            / snapshot_id
        ).resolve()
        if self.root not in path.parents:
            raise ValueError("非法快照路径")
        return path

    def create(
        self,
        *,
        owner_id: str,
        workspace_id: str,
        workspace_root: str,
        label: str,
    ) -> dict[str, Any]:
        snapshot_id = f"snap_{uuid.uuid4().hex[:20]}"
        target = self._snapshot_root(owner_id, workspace_id, snapshot_id)
        files_root = target / "files"
        files_root.mkdir(parents=True, exist_ok=False)
        source = Path(workspace_root).resolve()
        manifest: dict[str, dict[str, Any]] = {}
        for item in self.workspace.tree(workspace_root, max_depth=20, max_entries=10000):
            if item["kind"] != "file":
                continue
            relative = item["path"]
            parts = Path(relative).parts
            if any(part in IGNORED_DIRECTORIES or part in EXTRA_IGNORED for part in parts):
                continue
            if any(part.lower() in SENSITIVE_NAMES for part in parts):
                continue
            source_file = self.workspace.resolve(workspace_root, relative)
            destination = files_root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_file, destination)
            manifest[relative] = {
                "sha256": _sha256(source_file),
                "size": source_file.stat().st_size,
                "text": self.workspace.get_file_info(workspace_root, relative).get("text", False),
                "artifact": str(destination),
            }
        metadata = {
            "id": snapshot_id,
            "owner_id": owner_id,
            "workspace_id": workspace_id,
            "source": str(source),
            "label": label,
            "created_at": _now(),
            "manifest": manifest,
        }
        (target / "manifest.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return {"id": snapshot_id, "path": str(target), "manifest": manifest}

    def diff(
        self,
        before: dict[str, Any],
        after: dict[str, Any],
    ) -> list[dict[str, Any]]:
        before_files = before.get("manifest", {})
        after_files = after.get("manifest", {})
        removed = {
            path: item
            for path, item in before_files.items()
            if path not in after_files
        }
        added = {
            path: item
            for path, item in after_files.items()
            if path not in before_files
        }
        changes: list[dict[str, Any]] = []
        paired_removed: set[str] = set()
        paired_added: set[str] = set()
        for old_path, old_item in removed.items():
            rename = next(
                (
                    (new_path, new_item)
                    for new_path, new_item in added.items()
                    if new_path not in paired_added
                    and old_item["sha256"] == new_item["sha256"]
                ),
                None,
            )
            if rename:
                new_path, new_item = rename
                paired_removed.add(old_path)
                paired_added.add(new_path)
                changes.append(
                    {
                        "change_type": "renamed",
                        "path": new_path,
                        "before_path": old_path,
                        "before": old_item,
                        "after": new_item,
                    }
                )
        for old_path, old_item in removed.items():
            if old_path in paired_removed:
                continue
            changes.append(
                {
                    "change_type": "deleted",
                    "path": old_path,
                    "before_path": old_path,
                    "before": old_item,
                    "after": None,
                }
            )
        for new_path, new_item in added.items():
            if new_path in paired_added:
                continue
            changes.append(
                {
                    "change_type": "added",
                    "path": new_path,
                    "before_path": new_path,
                    "before": None,
                    "after": new_item,
                }
            )
        for path in sorted(set(before_files) & set(after_files)):
            old_item = before_files[path]
            new_item = after_files[path]
            if old_item["sha256"] == new_item["sha256"]:
                continue
            changes.append(
                {
                    "change_type": "modified",
                    "path": path,
                    "before_path": path,
                    "before": old_item,
                    "after": new_item,
                }
            )
        return changes

    def unified_diff(self, change: dict[str, Any]) -> str:
        kind = change["change_type"]
        before_path = change["before_path"]
        after_path = change["path"]
        before_item = change.get("before")
        after_item = change.get("after")
        if kind == "renamed":
            return f"renamed: {before_path} -> {after_path}\n"
        if not (before_item or after_item):
            return ""
        if not (before_item and before_item.get("text")) and not (
            after_item and after_item.get("text")
        ):
            return f"Binary file changed: {after_path or before_path}\n"
        before_text = ""
        after_text = ""
        if before_item:
            try:
                before_text = Path(before_item["artifact"]).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                return f"Binary file changed: {after_path or before_path}\n"
        if after_item:
            try:
                after_text = Path(after_item["artifact"]).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                return f"Binary file changed: {after_path or before_path}\n"
        return self.workspace.diff(
            after_path if kind != "deleted" else before_path,
            before_text,
            after_text,
        )

    def restore_change(
        self,
        *,
        workspace_root: str,
        change: dict[str, Any],
    ) -> dict[str, Any]:
        kind = change["change_type"]
        path = change["path"]
        before_path = change.get("before_path") or path
        after_item = change.get("after")
        before_item = change.get("before")
        current = self.workspace.resolve(workspace_root, path)
        if kind in {"modified", "renamed", "deleted"}:
            if current.exists() and after_item:
                if _sha256(current) != after_item["sha256"]:
                    raise ValueError(f"{path} 在命令后又被修改，拒绝覆盖")
        if kind == "added":
            if current.exists():
                if _sha256(current) != after_item["sha256"]:
                    raise ValueError(f"{path} 在命令后又被修改，拒绝覆盖")
                current.unlink()
            return {"path": path, "restored": True, "action": "delete_added"}
        destination = self.workspace.resolve(workspace_root, before_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if before_item is None:
            raise ValueError("缺少回滚前快照")
        shutil.copy2(before_item["artifact"], destination)
        if kind == "renamed" and before_path != path and current.exists():
            current.unlink()
        return {"path": before_path, "restored": True, "action": "restore_snapshot"}

    def prune(self) -> int:
        cutoff = datetime.now(timezone.utc).timestamp() - self.retention_days * 86400
        removed = 0
        for path in self.root.rglob("snap_*"):
            if path.is_dir() and path.stat().st_mtime < cutoff:
                shutil.rmtree(path, ignore_errors=True)
                removed += 1
        return removed
