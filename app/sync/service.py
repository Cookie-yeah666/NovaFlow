from __future__ import annotations

import json
import re
from typing import Any

from app.sync.store import SyncStore


class SyncValidationError(ValueError):
    pass


class SyncConflict(ValueError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


_FORBIDDEN_KEYS = {
    "content",
    "content_base64",
    "file",
    "file_bytes",
    "archive",
    "dataset",
    "snapshot",
    "snapshot_path",
    "diff",
    "diff_content",
    "storage_path",
    "local_path",
    "database",
    "database_path",
}
_WINDOWS_ABSOLUTE = re.compile(r"^[A-Za-z]:[\\/]")


def _validate_value(value: Any, *, key: str = "") -> None:
    normalized_key = key.lower()
    if normalized_key in _FORBIDDEN_KEYS:
        raise SyncValidationError(f"同步载荷不允许字段：{key}")
    if isinstance(value, bytes):
        raise SyncValidationError("同步载荷不允许二进制内容")
    if isinstance(value, str):
        text = value.strip()
        if _WINDOWS_ABSOLUTE.match(text) or text.startswith(("/", "\\\\")):
            raise SyncValidationError("同步载荷不允许本机绝对路径")
        if ".." in text.replace("\\", "/").split("/"):
            raise SyncValidationError("同步载荷不允许路径穿越")
        return
    if isinstance(value, dict):
        for child_key, child in value.items():
            _validate_value(child, key=str(child_key))
        return
    if isinstance(value, list):
        for child in value:
            _validate_value(child, key=key)


def _payload_json(payload: dict[str, Any]) -> str:
    if not isinstance(payload, dict):
        raise SyncValidationError("同步载荷必须是结构化对象")
    _validate_value(payload)
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    if len(encoded.encode("utf-8")) > 256 * 1024:
        raise SyncValidationError("单条同步载荷不能超过 256KB")
    return encoded


class SyncService:
    def __init__(self, store: SyncStore, *, device_id: str) -> None:
        self.store = store
        self.device_id = device_id

    def enqueue(
        self,
        *,
        owner_id: str,
        entity_type: str,
        entity_id: str,
        payload: dict[str, Any],
        project_id: str = "",
        idempotency_key: str = "",
        deleted_at: str = "",
    ) -> dict[str, Any]:
        if not owner_id or not entity_type or not entity_id:
            raise SyncValidationError("用户、实体类型和实体 ID 不能为空")
        key = idempotency_key.strip()
        if not key:
            raise SyncValidationError("同步请求必须提供幂等键")
        existing = self.store.outbox_by_idempotency(owner_id, key)
        if existing is not None:
            return {**existing, "duplicate": True}
        encoded = _payload_json(payload)
        current = self.store.get(owner_id, entity_type, entity_id)
        revision = int(current["revision"]) + 1 if current else 1
        return self.store.enqueue(
            owner_id=owner_id,
            device_id=self.device_id,
            entity_type=entity_type,
            entity_id=entity_id,
            project_id=project_id,
            revision=revision,
            idempotency_key=key,
            payload_json=encoded,
            deleted_at=deleted_at,
        )

    def apply_remote(
        self,
        *,
        owner_id: str,
        entity_type: str,
        entity_id: str,
        remote_revision: int,
        payload: dict[str, Any],
        project_id: str = "",
        deleted_at: str = "",
        device_id: str = "",
    ) -> dict[str, Any]:
        encoded = _payload_json(payload)
        current = self.store.get(owner_id, entity_type, entity_id)
        if current is None:
            return {
                **self.store.apply_remote(
                    owner_id=owner_id,
                    entity_type=entity_type,
                    entity_id=entity_id,
                    project_id=project_id,
                    revision=int(remote_revision),
                    payload_json=encoded,
                    deleted_at=deleted_at,
                    device_id=device_id or "remote",
                ),
                "status": "applied",
            }
        local_revision = int(current["revision"])
        if int(remote_revision) < local_revision:
            raise SyncConflict("远端版本早于本地版本", code="stale_remote")
        if int(remote_revision) == local_revision:
            if (
                str(current["payload_json"]) == encoded
                and str(current.get("deleted_at") or "") == deleted_at
            ):
                return {**current, "status": "equal"}
            self.store.add_conflict(
                owner_id=owner_id,
                entity_type=entity_type,
                entity_id=entity_id,
                local=current,
                remote_revision=remote_revision,
                remote_payload_json=encoded,
                remote_device_id=device_id or "remote",
                code="revision_conflict",
            )
            raise SyncConflict("同一 revision 出现不同内容", code="revision_conflict")
        if int(current.get("dirty") or 0):
            self.store.add_conflict(
                owner_id=owner_id,
                entity_type=entity_type,
                entity_id=entity_id,
                local=current,
                remote_revision=remote_revision,
                remote_payload_json=encoded,
                remote_device_id=device_id or "remote",
                code="local_dirty_conflict",
            )
            raise SyncConflict("本地存在未发送修改", code="local_dirty_conflict")
        return {
            **self.store.apply_remote(
                owner_id=owner_id,
                entity_type=entity_type,
                entity_id=entity_id,
                project_id=project_id,
                revision=int(remote_revision),
                payload_json=encoded,
                deleted_at=deleted_at,
                device_id=device_id or "remote",
            ),
            "status": "applied",
        }

    def pending(self, owner_id: str) -> list[dict[str, Any]]:
        return self.store.pending(owner_id)

    def mark_sent(self, owner_id: str, outbox_ids: list[str]) -> None:
        self.store.mark_sent(owner_id, outbox_ids)

    def conflicts(self, owner_id: str) -> list[dict[str, Any]]:
        return self.store.conflicts(owner_id)

    def get(self, owner_id: str, entity_type: str, entity_id: str) -> dict[str, Any]:
        record = self.store.get(owner_id, entity_type, entity_id)
        if record is None:
            raise KeyError(entity_id)
        return record

    def pull(self, owner_id: str, *, cursor: int = 0, limit: int = 200) -> dict[str, Any]:
        return self.store.pull(owner_id, cursor, limit)
