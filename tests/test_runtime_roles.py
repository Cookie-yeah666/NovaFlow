from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.config import reset_settings_cache
from app.deps import reset_container
from app.main import create_app


TOKEN = "runtime-role-test-token"


@pytest.fixture(autouse=True)
def reset_runtime_settings_after_test():
    yield
    os.environ.pop("STUDYFORGE_RUNTIME_ROLE", None)
    os.environ.pop("STUDYFORGE_RUNTIME_TOKEN", None)
    os.environ["STUDYFORGE_ENVIRONMENT"] = "development"
    reset_container()
    reset_settings_cache()


def _client_after_settings(monkeypatch, *, role: str, environment: str = "development"):
    monkeypatch.setenv("STUDYFORGE_RUNTIME_ROLE", role)
    monkeypatch.setenv("STUDYFORGE_RUNTIME_TOKEN", TOKEN)
    monkeypatch.setenv("STUDYFORGE_ENVIRONMENT", environment)
    reset_container()
    reset_settings_cache()
    return TestClient(create_app())


def test_web_agent_requests_are_not_rejected_by_desktop_gate(monkeypatch) -> None:
    with _client_after_settings(monkeypatch, role="cloud") as client:
        response = client.post(
            "/api/v1/agent/tasks",
            json={"message": "run this on a cloud host"},
        )

    assert response.status_code == 400
    assert response.json()["detail"]["code"] != "desktop_required"


def test_production_without_explicit_role_maps_to_cloud(monkeypatch) -> None:
    monkeypatch.delenv("STUDYFORGE_RUNTIME_ROLE", raising=False)
    monkeypatch.setenv("STUDYFORGE_ENVIRONMENT", "production")
    reset_container()
    reset_settings_cache()

    with TestClient(create_app()) as client:
        response = client.get("/api/v1/runtime/status")

    assert response.status_code == 200
    assert response.json()["role"] == "cloud"
    assert response.json()["capabilities"]["agent_execute"]["allowed"] is True
    assert response.json()["capabilities"]["science_compute"]["allowed"] is False


def test_desktop_local_role_reports_local_capabilities(monkeypatch) -> None:
    with _client_after_settings(monkeypatch, role="desktop-local") as client:
        response = client.get(
            "/api/v1/runtime/status",
            headers={
                "host": "127.0.0.1",
                "X-StudyForge-Runtime-Token": TOKEN,
            },
        )

    assert response.status_code == 200
    data = response.json()
    assert data["role"] == "desktop-local"
    assert data["capabilities"]["agent_execute"]["allowed"] is True
    assert data["capabilities"]["science_compute"]["allowed"] is True
    assert data["capabilities"]["raw_file_storage"]["allowed"] is True


def test_desktop_local_root_keeps_application_shell(monkeypatch) -> None:
    with _client_after_settings(monkeypatch, role="desktop-local") as client:
        response = client.get(
            "/",
            headers={
                "host": "127.0.0.1:43123",
                "X-StudyForge-Runtime-Token": TOKEN,
            },
        )

    assert response.status_code == 200
    assert 'id="app-shell"' in response.text


def test_cloud_runtime_status_opens_web_agent_but_keeps_science_hidden(monkeypatch) -> None:
    with _client_after_settings(monkeypatch, role="cloud") as client:
        response = client.get("/api/v1/runtime/status")

    assert response.status_code == 200
    data = response.json()
    assert data["role"] == "cloud"
    assert data["capabilities"]["agent_execute"]["allowed"] is True
    assert data["capabilities"]["local_terminal"]["allowed"] is True
    assert data["capabilities"]["science_compute"]["allowed"] is False
    assert data["capabilities"]["raw_file_storage"]["allowed"] is True
