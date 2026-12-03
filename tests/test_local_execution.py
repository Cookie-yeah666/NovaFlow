from __future__ import annotations

import base64
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import reset_settings_cache
from app.deps import reset_container
from app.main import create_app


TOKEN = "local-execution-test-token"


@pytest.fixture(autouse=True)
def reset_state():
    yield
    os.environ.pop("STUDYFORGE_RUNTIME_ROLE", None)
    os.environ.pop("STUDYFORGE_RUNTIME_TOKEN", None)
    os.environ["STUDYFORGE_ENVIRONMENT"] = "development"
    reset_container()
    reset_settings_cache()


def _client(monkeypatch, tmp_path: Path, role: str):
    monkeypatch.setenv("STUDYFORGE_RUNTIME_ROLE", role)
    monkeypatch.setenv("STUDYFORGE_RUNTIME_TOKEN", TOKEN)
    monkeypatch.setenv("STUDYFORGE_DATA_DIR", str(tmp_path / role))
    reset_container()
    reset_settings_cache()
    return TestClient(create_app())


def _desktop_headers():
    return {
        "host": "127.0.0.1",
        "X-StudyForge-Runtime-Token": TOKEN,
        "X-StudyForge-Runtime-Request": "1",
    }


def test_web_keeps_agent_and_file_routes_open_but_hides_science_module(
    monkeypatch,
    tmp_path,
) -> None:
    data_root = tmp_path / "cloud"
    with _client(monkeypatch, tmp_path, "cloud") as client:
        responses = {
            "agent": client.post("/api/v1/agent/tasks", json={"message": "run"}),
            "science": client.post(
                "/api/v1/science/projects",
                json={"name": "不应创建", "experiment_type": "math_modeling"},
            ),
            "library": client.post(
                "/api/v1/library/documents",
                json={"filename": "private.pdf", "content_base64": "cHJpdmF0ZQ=="},
            ),
            "materials": client.post(
                "/api/v1/learning/courses/course-1/materials/upload",
                json={"filename": "notes.pdf", "content_base64": "cHJpdmF0ZQ=="},
            ),
        }

    assert responses["science"].status_code == 403
    assert (
        responses["science"].json()["detail"]["code"]
        == "desktop_required"
    )
    for name in ("agent", "library", "materials"):
        detail = responses[name].json().get("detail")
        code = detail.get("code") if isinstance(detail, dict) else ""
        assert code != "desktop_required"
    assert not (data_root / "science" / "projects").exists()


def test_desktop_local_runs_registered_science_method_in_local_process(monkeypatch, tmp_path) -> None:
    with _client(monkeypatch, tmp_path, "desktop-local") as client:
        project_response = client.post(
            "/api/v1/science/projects",
            json={"name": "本地回归实验", "experiment_type": "math_modeling"},
            headers=_desktop_headers(),
        )
        assert project_response.status_code == 200, project_response.text
        project = project_response.json()

        csv_data = b"x,y\n0,1\n1,3\n2,5\n3,7\n"
        dataset_response = client.post(
            f"/api/v1/science/projects/{project['id']}/datasets",
            json={
                "filename": "local.csv",
                "content_base64": base64.b64encode(csv_data).decode(),
                "name": "local",
                "source": "desktop-pytest",
            },
            headers=_desktop_headers(),
        )
        assert dataset_response.status_code == 200, dataset_response.text
        dataset = dataset_response.json()

        job_response = client.post(
            f"/api/v1/science/projects/{project['id']}/runs",
            json={
                "dataset_id": dataset["id"],
                "method_id": "linear_regression",
                "parameters": {
                    "x_columns": ["x"],
                    "y_column": "y",
                    "alpha": 0.05,
                },
            },
            headers=_desktop_headers(),
        )
        assert job_response.status_code == 200, job_response.text
        job = job_response.json()
        deadline = time.time() + 20
        while time.time() < deadline:
            current = client.get(
                f"/api/v1/science/projects/{project['id']}/jobs/{job['id']}",
                headers=_desktop_headers(),
            )
            assert current.status_code == 200, current.text
            job = current.json()
            if job["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.15)
        assert job["status"] == "succeeded", job
        run_response = client.get(
            f"/api/v1/science/projects/{project['id']}/runs/{job['run_id']}",
            headers=_desktop_headers(),
        )
        assert run_response.status_code == 200, run_response.text
        run = run_response.json()

    assert job["status"] == "succeeded", job
    assert run["results"]["coefficients"][1]["estimate"] == pytest.approx(2.0)
