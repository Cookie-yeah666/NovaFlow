from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import reset_settings_cache
from app.deps import reset_container
from app.main import create_app
from app.sync.service import SyncConflict, SyncService, SyncValidationError
from app.sync.store import SyncStore


def _service(tmp_path: Path) -> SyncService:
    return SyncService(SyncStore(tmp_path / "sync.db"), device_id="device-a")


def _record(**overrides):
    values = {
        "entity_type": "task",
        "entity_id": "task-1",
        "project_id": "project-1",
        "payload": {"title": "完成实验报告", "status": "todo"},
        "idempotency_key": "operation-1",
    }
    values.update(overrides)
    return values


def test_sync_enqueue_is_idempotent_and_increments_revision(tmp_path) -> None:
    service = _service(tmp_path)

    first = service.enqueue(owner_id="student-1", **_record())
    duplicate = service.enqueue(owner_id="student-1", **_record())
    next_revision = service.enqueue(
        owner_id="student-1",
        **_record(idempotency_key="operation-2", payload={"title": "更新任务"}),
    )

    assert first["revision"] == 1
    assert duplicate["id"] == first["id"]
    assert duplicate["duplicate"] is True
    assert next_revision["revision"] == 2
    assert len(service.pending("student-1")) == 2


def test_sync_rejects_files_archives_snapshots_and_absolute_paths(tmp_path) -> None:
    service = _service(tmp_path)

    for payload in (
        {"content": "source code"},
        {"content_base64": "c291cmNl"},
        {"archive": "project.zip"},
        {"snapshot": "snapshot-1"},
        {"diff": "--- a\n+++ b"},
        {"storage_path": "D:\\private\\project.py"},
        {"note": "C:\\Users\\student\\secret.txt"},
        {"note": "/home/student/secret.txt"},
    ):
        with pytest.raises(SyncValidationError):
            service.enqueue(
                owner_id="student-1",
                **_record(
                    payload=payload,
                    idempotency_key=f"invalid-{len(str(payload))}-{next(iter(payload))}",
                ),
            )


def test_sync_rejects_stale_remote_and_preserves_local_revision(tmp_path) -> None:
    service = _service(tmp_path)
    local = service.enqueue(owner_id="student-1", **_record())

    with pytest.raises(SyncConflict) as stale:
        service.apply_remote(
            owner_id="student-1",
            entity_type="task",
            entity_id="task-1",
            project_id="project-1",
            remote_revision=0,
            payload={"title": "旧标题"},
            device_id="device-b",
        )

    assert stale.value.code == "stale_remote"
    assert service.get("student-1", "task", "task-1")["revision"] == local["revision"]


def test_sync_preserves_divergent_equal_revision_as_conflict(tmp_path) -> None:
    service = _service(tmp_path)
    service.enqueue(owner_id="student-1", **_record())

    with pytest.raises(SyncConflict) as conflict:
        service.apply_remote(
            owner_id="student-1",
            entity_type="task",
            entity_id="task-1",
            project_id="project-1",
            remote_revision=1,
            payload={"title": "另一个设备的修改"},
            device_id="device-b",
        )

    assert conflict.value.code == "revision_conflict"
    conflicts = service.conflicts("student-1")
    assert len(conflicts) == 1
    assert conflicts[0]["status"] == "open"


def test_sync_accepts_tombstone_and_remote_cursor(tmp_path) -> None:
    service = _service(tmp_path)
    service.apply_remote(
        owner_id="student-1",
        entity_type="task",
        entity_id="task-9",
        project_id="project-1",
        remote_revision=2,
        payload={},
        deleted_at="2026-11-27T00:00:00+00:00",
        device_id="device-b",
    )
    page = service.pull("student-1", cursor=0)

    assert page["items"][0]["deleted_at"]
    assert page["cursor"] >= 1


def test_cloud_api_accepts_structured_sync_but_rejects_file_content(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("STUDYFORGE_RUNTIME_ROLE", "cloud")
    monkeypatch.setenv("STUDYFORGE_DATA_DIR", str(tmp_path / "cloud-data"))
    reset_container()
    reset_settings_cache()
    try:
        with TestClient(create_app()) as client:
            structured = client.post(
                "/api/v1/sync/outbox",
                json={
                    "entity_type": "task",
                    "entity_id": "task-1",
                    "project_id": "project-1",
                    "payload": {"title": "云端允许的结构化任务"},
                    "idempotency_key": "cloud-structured-1",
                },
            )
            raw_file = client.post(
                "/api/v1/sync/outbox",
                json={
                    "entity_type": "task",
                    "entity_id": "task-2",
                    "payload": {"content": "source code"},
                    "idempotency_key": "cloud-raw-file-1",
                },
            )
    finally:
        reset_container()
        reset_settings_cache()

    assert structured.status_code == 200
    assert raw_file.status_code == 422


def test_task_and_course_mutations_enter_structured_outbox() -> None:
    unique = uuid.uuid4().hex[:6]
    test_week = 40 + int(unique[:2], 16) % 15
    with TestClient(create_app()) as client:
        login = client.post(
            "/api/v1/experience/login",
            json={"student_id": "2527405091", "password": "740591"},
        )
        assert login.status_code == 200
        task = client.post(
            "/api/v1/learning/tasks",
            json={"tasks": [{"title": "同步任务", "detail": "结构化记录", "duration_min": 30}]},
        )
        course = client.post(
            "/api/v1/learning/courses",
            json={
                "name": f"同步课程-{unique}",
                "weekday": 1,
                "start_time": "04:00",
                "end_time": "04:45",
                "location": "A101",
                "teacher": "王老师",
                "note": "课程备注",
                "color": "#227766",
                "credits": 2,
                "week_numbers": [test_week],
            },
        )
        outbox = client.get("/api/v1/sync/outbox")

    assert task.status_code == 200, task.text
    assert course.status_code == 200, course.text
    records = outbox.json()["items"]
    assert any(item["entity_type"] == "task" for item in records)
    assert any(item["entity_type"] == "course" for item in records)
