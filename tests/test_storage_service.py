from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, reset_settings_cache
from app.deps import reset_container
from app.main import create_app
from app.runtime import RuntimeRole
from app.storage.migrations import StorageMigration
from app.storage.service import StorageError, StorageService


def _service(tmp_path: Path, *, role: str = "desktop-local", quota: int = 1024) -> StorageService:
    settings = Settings(
        data_dir=tmp_path / "data",
        runtime_role=role,
        storage_quota_bytes=quota,
    )
    return StorageService(settings)


def test_storage_rejects_traversal_absolute_names_and_symlink_escape(tmp_path) -> None:
    service = _service(tmp_path)

    for filename in ("../secret.txt", "..\\secret.txt", str(tmp_path / "secret.txt")):
        with pytest.raises(StorageError):
            service.save(
                namespace="projects",
                owner_id="student-1",
                project_id="project-1",
                filename=filename,
                data=b"secret",
            )

    owner_root = service.owner_root("library", "student-1")
    outside = tmp_path / "outside"
    outside.mkdir()
    link = owner_root / "escape"
    try:
        os.symlink(outside, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        if os.name != "nt":
            pytest.skip("Symbolic links are unavailable in this environment")
        created = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(outside)],
            capture_output=True,
            text=True,
            check=False,
        )
        if created.returncode != 0:
            pytest.skip("Neither symbolic links nor junctions are available")
    with pytest.raises(StorageError):
        service.save(
            namespace="library",
            owner_id="student-1",
            filename="escape/secret.txt",
            data=b"secret",
        )


def test_storage_isolates_owners_and_reports_hash_and_mime(tmp_path) -> None:
    service = _service(tmp_path)
    first = service.save(
        namespace="library",
        owner_id="student-1",
        filename="chapter.txt",
        data="第一章".encode(),
    )
    second = service.save(
        namespace="library",
        owner_id="student-2",
        filename="chapter.txt",
        data="第二章".encode(),
    )

    assert first["storage_key"] != second["storage_key"]
    assert first["mime_type"].startswith("text/plain")
    assert first["sha256"] != second["sha256"]
    assert service.read(first, owner_id="student-1") == "第一章".encode()
    with pytest.raises(StorageError):
        service.read(first, owner_id="student-2")


def test_storage_move_to_trash_restore_and_integrity(tmp_path) -> None:
    service = _service(tmp_path)
    record = service.save(
        namespace="projects",
        owner_id="student-1",
        project_id="project-1",
        filename="notes.md",
        data=b"# notes",
    )

    trashed = service.delete(record, owner_id="student-1")
    with pytest.raises(StorageError):
        service.read(record, owner_id="student-1")
    assert "/trash-" in trashed["trash_key"]
    assert trashed["trash_key"] != record["storage_key"]

    restored = service.restore(trashed, owner_id="student-1")
    assert service.read(restored, owner_id="student-1") == b"# notes"
    assert service.integrity(restored, owner_id="student-1")["valid"] is True


def test_storage_quota_is_enforced_before_write(tmp_path) -> None:
    service = _service(tmp_path, quota=10)
    service.save(
        namespace="projects",
        owner_id="student-1",
        filename="first.bin",
        data=b"123456",
    )

    with pytest.raises(StorageError, match="配额"):
        service.save(
            namespace="projects",
            owner_id="student-1",
            filename="second.bin",
            data=b"123456",
        )


def test_cloud_role_rejects_raw_file_persistence(tmp_path) -> None:
    service = _service(tmp_path, role="cloud")

    assert service.role is RuntimeRole.CLOUD
    with pytest.raises(StorageError, match="Desktop"):
        service.save(
            namespace="agent/workspaces",
            owner_id="student-1",
            filename="main.py",
            data=b"print('cloud must reject this')",
        )


def test_legacy_roots_keep_existing_module_locations(tmp_path) -> None:
    service = _service(tmp_path)

    assert service.legacy_root("agent/workspaces") == tmp_path / "data" / "agent_workspaces"
    assert service.legacy_root("agent/snapshots") == tmp_path / "data" / "agent_snapshots"
    assert service.legacy_root("science") == tmp_path / "data" / "science"
    assert service.legacy_root("library") == tmp_path / "data" / "library"


def test_storage_migration_copies_verifies_and_rolls_back(tmp_path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "one.txt").write_text("one", encoding="utf-8")
    nested = source / "nested"
    nested.mkdir()
    (nested / "two.bin").write_bytes(b"two")
    target = tmp_path / "target"
    migration = StorageMigration(source, target)

    plan = migration.plan()
    assert plan["file_count"] == 2
    assert len(plan["manifest"]) == 2

    result = migration.apply()
    assert result["target"] == str(target.resolve())
    assert (target / "one.txt").read_text(encoding="utf-8") == "one"
    assert (target / "nested" / "two.bin").read_bytes() == b"two"
    assert source.exists()

    rolled_back = migration.rollback()
    assert rolled_back["source_preserved"] is True
    assert source.exists()
    assert not target.exists()


def test_storage_status_api_reports_boundary(monkeypatch, tmp_path) -> None:
    original_data_dir = os.environ.get("STUDYFORGE_DATA_DIR", "")
    token = "storage-api-runtime-token"
    monkeypatch.setenv("STUDYFORGE_RUNTIME_ROLE", "desktop-local")
    monkeypatch.setenv("STUDYFORGE_RUNTIME_TOKEN", token)
    monkeypatch.setenv("STUDYFORGE_DATA_DIR", str(tmp_path / "api-data"))
    reset_container()
    reset_settings_cache()
    try:
        with TestClient(create_app()) as client:
            response = client.get(
                "/api/v1/storage/status",
                headers={
                    "host": "127.0.0.1",
                    "X-StudyForge-Runtime-Token": token,
                },
            )
    finally:
        os.environ.pop("STUDYFORGE_RUNTIME_ROLE", None)
        os.environ.pop("STUDYFORGE_RUNTIME_TOKEN", None)
        os.environ["STUDYFORGE_DATA_DIR"] = original_data_dir
        reset_container()
        reset_settings_cache()

    assert response.status_code == 200
    data = response.json()
    assert data["role"] == "desktop-local"
    assert data["legacy_compatible"] is True
    assert "projects" in data["namespaces"]
