from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes_internships import router
from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.deps import get_internship_service
from app.internships.service import InternshipService
from app.internships.store import InternshipStore
from tests.test_internship_api import insert_job


def client_for(
    tmp_path: Path,
    user_id: str,
) -> tuple[TestClient, InternshipStore]:
    store = InternshipStore(tmp_path / "internships.db")
    insert_job(store)
    service = InternshipService(store, sources=[], connector_factory=lambda _: None)
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: AuthUser(
        user_id=user_id,
        username=user_id,
    )
    app.dependency_overrides[get_internship_service] = lambda: service
    return TestClient(app), store


def test_save_is_idempotent_and_listed_for_owner(tmp_path: Path) -> None:
    api, _ = client_for(tmp_path, "user-a")

    first = api.post("/api/v1/internships/jobs/job-1/save")
    second = api.post("/api/v1/internships/jobs/job-1/save")
    saved = api.get("/api/v1/internships/saved")

    assert first.status_code == 200
    assert second.status_code == 200
    assert saved.status_code == 200
    assert saved.json()["items"][0]["job_id"] == "job-1"


def test_other_user_cannot_remove_bookmark(tmp_path: Path) -> None:
    api_a, _ = client_for(tmp_path, "user-a")
    api_a.post("/api/v1/internships/jobs/job-1/save")

    api_b, _ = client_for(tmp_path, "user-b")
    removed = api_b.delete("/api/v1/internships/jobs/job-1/save")
    saved = api_a.get("/api/v1/internships/saved")

    assert removed.status_code == 200
    assert removed.json()["removed"] is False
    assert len(saved.json()["items"]) == 1


def test_saved_closed_job_remains_visible(tmp_path: Path) -> None:
    api, store = client_for(tmp_path, "user-a")
    api.post("/api/v1/internships/jobs/job-1/save")
    store.set_job_status("job-1", "closed")

    saved = api.get("/api/v1/internships/saved")

    assert saved.status_code == 200
    assert saved.json()["items"][0]["status"] == "closed"
