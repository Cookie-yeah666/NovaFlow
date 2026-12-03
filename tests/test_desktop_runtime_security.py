from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import reset_settings_cache
from app.deps import reset_container
from app.desktop.runtime import RuntimeLaunchConfig
from app.main import create_app


TOKEN = "runtime-test-token-0123456789abcdef"


@pytest.fixture(autouse=True)
def reset_runtime_state():
    yield
    os.environ.pop("STUDYFORGE_RUNTIME_ROLE", None)
    os.environ.pop("STUDYFORGE_RUNTIME_TOKEN", None)
    os.environ["STUDYFORGE_ENVIRONMENT"] = "development"
    reset_container()
    reset_settings_cache()


def _desktop_client(monkeypatch, tmp_path: Path) -> TestClient:
    monkeypatch.setenv("STUDYFORGE_RUNTIME_ROLE", "desktop-local")
    monkeypatch.setenv("STUDYFORGE_RUNTIME_TOKEN", TOKEN)
    monkeypatch.setenv("STUDYFORGE_DATA_DIR", str(tmp_path / "desktop-data"))
    reset_container()
    reset_settings_cache()
    return TestClient(create_app())


def _headers(**extra: str) -> dict[str, str]:
    return {
        "host": "127.0.0.1:43123",
        "X-StudyForge-Runtime-Token": TOKEN,
        **extra,
    }


def test_desktop_runtime_requires_secret_token(monkeypatch, tmp_path) -> None:
    with _desktop_client(monkeypatch, tmp_path) as client:
        missing = client.get("/api/v1/runtime/status", headers={"host": "127.0.0.1"})
        wrong = client.get(
            "/api/v1/runtime/status",
            headers={
                "host": "127.0.0.1",
                "X-StudyForge-Runtime-Token": "wrong",
            },
        )
        valid = client.get("/api/v1/runtime/status", headers=_headers())

    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert valid.status_code == 200


def test_desktop_runtime_rejects_hostile_host_and_origin(monkeypatch, tmp_path) -> None:
    with _desktop_client(monkeypatch, tmp_path) as client:
        bad_host = client.get(
            "/api/v1/runtime/status",
            headers={**_headers(), "host": "attacker.example"},
        )
        bad_origin = client.get(
            "/api/v1/runtime/status",
            headers={**_headers(), "origin": "https://attacker.example"},
        )
        tauri_origin = client.get(
            "/api/v1/runtime/status",
            headers={**_headers(), "origin": "tauri://localhost"},
        )

    assert bad_host.status_code == 403
    assert bad_origin.status_code == 403
    assert tauri_origin.status_code == 200


def test_desktop_mutations_require_csrf_marker(monkeypatch, tmp_path) -> None:
    payload = {
        "entity_type": "task",
        "entity_id": "task-1",
        "payload": {"title": "本地任务"},
        "idempotency_key": "desktop-csrf-1",
    }
    with _desktop_client(monkeypatch, tmp_path) as client:
        missing = client.post("/api/v1/sync/outbox", json=payload, headers=_headers())
        valid = client.post(
            "/api/v1/sync/outbox",
            json=payload,
            headers=_headers(**{"X-StudyForge-Runtime-Request": "1"}),
        )

    assert missing.status_code == 403
    assert valid.status_code == 200


def test_desktop_status_never_returns_runtime_token(monkeypatch, tmp_path) -> None:
    with _desktop_client(monkeypatch, tmp_path) as client:
        response = client.get("/api/v1/runtime/status", headers=_headers())

    assert response.status_code == 200
    assert TOKEN not in response.text


def test_launch_config_uses_dynamic_loopback_port_and_atomic_handshake(tmp_path) -> None:
    config = RuntimeLaunchConfig.create(tmp_path / "handshake-data")
    payload = json.loads(config.handshake_path.read_text(encoding="utf-8"))

    assert config.host == "127.0.0.1"
    assert config.port > 0
    assert len(config.token) >= 43
    assert payload["port"] == config.port
    assert payload["token"] == config.token
    assert payload["url"].startswith("http://127.0.0.1:")
    assert config.token not in payload["url"]
    if os.name != "nt":
        assert (config.handshake_path.stat().st_mode & 0o077) == 0
