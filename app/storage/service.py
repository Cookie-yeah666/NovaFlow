from __future__ import annotations

import hashlib
import json
import mimetypes
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from typing import Any, Literal

from app.config import Settings
from app.runtime import RuntimeRole, resolve_runtime_role


StorageNamespace = Literal[
    "projects",
    "agent/workspaces",
    "agent/snapshots",
    "science",
    "library",
    "trash",
    "metadata",
    "temp",
    "runtime",
]

_NAMESPACES = {
    "projects",
    "agent/workspaces",
    "agent/snapshots",
    "science",
    "library",
    "trash",
    "metadata",
    "temp",
    "runtime",
}


class StorageError(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _token(value: str) -> str:
    return hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:24]


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class StorageService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.data_root = Path(settings.data_dir).resolve()
        self.role = resolve_runtime_role(settings)
        self.quota_bytes = max(0, int(settings.storage_quota_bytes))
        self._roots = {
            "projects": self.data_root / "projects",
            "agent/workspaces": self.data_root / settings.agent_workspaces_dir,
            "agent/snapshots": self.data_root / settings.agent_snapshots_dir,
            "science": self.data_root / settings.science_root_dir,
            "library": self.data_root / settings.library_dir,
            "trash": self.data_root / "trash",
            "metadata": self.data_root / "storage_metadata",
            "temp": self.data_root / "storage_temp",
            "runtime": self.data_root / "runtime",
        }
        for root in self._roots.values():
            root.mkdir(parents=True, exist_ok=True)

    def _require_namespace(self, namespace: str) -> str:
        if namespace not in _NAMESPACES:
            raise StorageError("未知存储命名空间")
        return namespace

    def legacy_root(self, namespace: str) -> Path:
        return self._roots[self._require_namespace(namespace)]

    def owner_root(self, namespace: str, owner_id: str) -> Path:
        if not str(owner_id).strip():
            raise StorageError("缺少用户标识")
        root = self.legacy_root(namespace) / _token(owner_id)
        root.mkdir(parents=True, exist_ok=True)
        return root

    @staticmethod
    def _safe_filename(filename: str) -> str:
        raw = str(filename or "").strip()
        if not raw:
            raise StorageError("文件名不能为空")
        if "\x00" in raw or "\n" in raw or "\r" in raw:
            raise StorageError("文件名包含非法字符")
        windows = PureWindowsPath(raw)
        path = Path(raw)
        if (
            windows.is_absolute()
            or path.is_absolute()
            or "/" in raw.replace("\\", "/")
            or "\\" in raw
        ):
            raise StorageError("不允许绝对路径或目录路径")
        if raw in {".", ".."} or path.name != raw:
            raise StorageError("不允许路径穿越")
        safe = "".join(
            character
            for character in raw
            if character.isprintable() and character not in '<>:"|?*'
        ).strip(" .")
        if not safe:
            raise StorageError("文件名无效")
        return safe[:180]

    def _resolve_key(self, namespace: str, storage_key: str) -> Path:
        key = str(storage_key or "").replace("\\", "/")
        parts = Path(key).parts
        if not key or Path(key).is_absolute() or any(part in {"", ".", ".."} for part in parts):
            raise StorageError("非法存储路径")
        root = self.legacy_root(namespace).resolve()
        target = (root / Path(*parts)).resolve(strict=False)
        if target != root and root not in target.parents:
            raise StorageError("存储路径越界")
        current = root
        for part in target.relative_to(root).parts:
            current = current / part
            if current.exists() and current.is_symlink():
                raise StorageError("存储路径不允许符号链接")
        return target

    def _owner_usage(self, owner_id: str) -> int:
        token = _token(owner_id)
        total = 0
        for root in self._roots.values():
            owner_root = root / token
            if owner_root.exists():
                total += sum(
                    item.stat().st_size
                    for item in owner_root.rglob("*")
                    if item.is_file() and not item.is_symlink()
                )
        return total

    def save(
        self,
        *,
        namespace: str,
        owner_id: str,
        filename: str,
        data: bytes,
        project_id: str = "",
    ) -> dict[str, Any]:
        namespace = self._require_namespace(namespace)
        if namespace == "trash":
            raise StorageError("trash 命名空间由删除操作管理")
        if self.role is RuntimeRole.CLOUD and namespace != "metadata":
            raise StorageError("云端不保存原始文件；此操作需要 NovaFlow Desktop")
        if not isinstance(data, bytes):
            raise StorageError("文件内容必须是 bytes")
        projected = self._owner_usage(owner_id) + len(data)
        if self.quota_bytes and projected > self.quota_bytes:
            raise StorageError("本地存储配额不足")
        safe_name = self._safe_filename(filename)
        project_segment = _token(project_id) if project_id else "personal"
        object_id = f"object-{uuid.uuid4().hex}"
        storage_key = f"{_token(owner_id)}/{project_segment}/{object_id}/{safe_name}"
        target = self._resolve_key(namespace, storage_key)
        target.parent.mkdir(parents=True, exist_ok=False)
        temporary = target.with_name(target.name + ".part")
        temporary.write_bytes(data)
        temporary.replace(target)
        record = {
            "id": object_id,
            "namespace": namespace,
            "owner_token": _token(owner_id),
            "project_token": project_segment,
            "filename": safe_name,
            "storage_key": storage_key,
            "path": str(target),
            "size": len(data),
            "sha256": _sha256(data),
            "mime_type": mimetypes.guess_type(safe_name)[0] or "application/octet-stream",
            "created_at": _now(),
        }
        (target.parent / ".studyforge-storage.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return record

    def _require_record_owner(self, record: dict[str, Any], owner_id: str) -> None:
        if record.get("owner_token") != _token(owner_id):
            raise StorageError("无权访问该存储对象")

    def read(self, record: dict[str, Any], *, owner_id: str) -> bytes:
        self._require_record_owner(record, owner_id)
        path = self._resolve_key(str(record["namespace"]), str(record["storage_key"]))
        if not path.is_file():
            raise StorageError("存储对象不存在")
        return path.read_bytes()

    def delete(self, record: dict[str, Any], *, owner_id: str) -> dict[str, Any]:
        self._require_record_owner(record, owner_id)
        source = self._resolve_key(str(record["namespace"]), str(record["storage_key"]))
        if not source.exists():
            raise StorageError("存储对象不存在")
        trash_key = (
            f"{record['owner_token']}/trash-{uuid.uuid4().hex}/"
            + source.parent.name
        )
        target = self._resolve_key("trash", trash_key)
        target.parent.mkdir(parents=True, exist_ok=False)
        shutil.move(str(source.parent), str(target))
        metadata_path = target / ".studyforge-storage.json"
        if metadata_path.exists():
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            metadata["trash_key"] = trash_key
            metadata["deleted_at"] = _now()
            metadata_path.write_text(
                json.dumps(metadata, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        return {**record, "trash_key": trash_key, "deleted_at": _now()}

    def restore(self, trashed: dict[str, Any], *, owner_id: str) -> dict[str, Any]:
        self._require_record_owner(trashed, owner_id)
        trash_dir = self._resolve_key("trash", str(trashed["trash_key"]))
        metadata_path = trash_dir / ".studyforge-storage.json"
        if not metadata_path.is_file():
            raise StorageError("回收站对象不存在")
        record = json.loads(metadata_path.read_text(encoding="utf-8"))
        self._require_record_owner(record, owner_id)
        target = self._resolve_key(str(record["namespace"]), str(record["storage_key"]))
        if target.parent.exists():
            raise StorageError("原存储位置已被占用")
        target.parent.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(trash_dir), str(target.parent))
        current = self._resolve_key(str(record["namespace"]), str(record["storage_key"]))
        if _sha256(current.read_bytes()) != record["sha256"]:
            raise StorageError("恢复后的文件完整性校验失败")
        return record

    def integrity(self, record: dict[str, Any], *, owner_id: str) -> dict[str, Any]:
        self._require_record_owner(record, owner_id)
        path = self._resolve_key(str(record["namespace"]), str(record["storage_key"]))
        if not path.is_file():
            return {"valid": False, "exists": False, "hash_matches": False}
        digest = _sha256(path.read_bytes())
        return {
            "valid": digest == record.get("sha256"),
            "exists": True,
            "hash_matches": digest == record.get("sha256"),
            "actual_sha256": digest,
        }

    def status(self) -> dict[str, Any]:
        return {
            "role": self.role.value,
            "namespaces": sorted(_NAMESPACES),
            "legacy_compatible": True,
            "quota_bytes": self.quota_bytes,
            "data_root": str(self.data_root),
        }
