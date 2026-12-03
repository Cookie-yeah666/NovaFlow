from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes_internships import router
from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.deps import get_internship_ai, get_internship_service
from app.internships.ai import InternshipAIService
from app.internships.models import InternshipPreferences
from app.internships.service import InternshipService
from app.internships.store import InternshipStore


def insert_job(store: InternshipStore) -> None:
    job = {
        "job_id": "job-1",
        "company": "星河智算",
        "title": "AI 应用开发实习生",
        "location_raw": "上海 / 远程",
        "remote_mode": "onsite_or_remote",
        "salary_raw": "260-350元/天",
        "salary_min": 260,
        "salary_max": 350,
        "salary_currency": "CNY",
        "salary_period": "DAY",
        "duration_months": 3,
        "days_per_week": 4,
        "requirements_text": "熟悉 Python；RAG 项目经验优先。",
        "required_skills": ["Python"],
        "preferred_skills": ["RAG"],
        "description_excerpt": "参与知识库问答产品。",
        "status": "live",
    }
    link = {
        "source_id": "greenhouse",
        "source_job_id": "123",
        "source_kind": "official_api",
        "source_url": "https://example.com/jobs/123",
        "apply_url": "https://example.com/jobs/123",
        "last_seen_at": "2026-12-02T00:00:00+00:00",
    }
    store.upsert_job(job, link)


def client(
    tmp_path: Path,
    *,
    role: str = "student",
) -> tuple[TestClient, InternshipService]:
    store = InternshipStore(tmp_path / "internships.db")
    insert_job(store)
    service = InternshipService(store, sources=[], connector_factory=lambda _: None)
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    user = AuthUser(user_id="user-a", username="student", role=role)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_internship_service] = lambda: service
    return TestClient(app), service


def test_categories_expose_only_computer(tmp_path: Path) -> None:
    api, _ = client(tmp_path)

    response = api.get("/api/v1/internships/categories")

    assert response.status_code == 200
    items = response.json()["items"]
    assert items[0]["id"] == "computer"
    assert items[0]["enabled"] is True
    assert all(item["enabled"] is False for item in items[1:])


def test_jobs_apply_filters_and_return_source_state(tmp_path: Path) -> None:
    api, _ = client(tmp_path)

    response = api.get(
        "/api/v1/internships/jobs",
        params={
            "q": "RAG",
            "city": "上海",
            "salary_min": 200,
            "salary_period": "DAY",
            "remote": "true",
            "skill": ["Python"],
            "limit": 20,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["job_id"] == "job-1"
    assert "last_refreshed_at" in body
    assert "source_summary" in body


def test_job_detail_includes_source_link(tmp_path: Path) -> None:
    api, _ = client(tmp_path)

    response = api.get("/api/v1/internships/jobs/job-1")

    assert response.status_code == 200
    assert response.json()["source_links"][0]["source_job_id"] == "123"


def test_student_cannot_trigger_admin_sync(tmp_path: Path) -> None:
    api, _ = client(tmp_path, role="student")

    response = api.post("/api/v1/internships/admin/sync")

    assert response.status_code == 403


def test_admin_sync_queues_work_without_fetching_inside_request(
    tmp_path: Path,
) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    insert_job(store)
    calls: list[str] = []

    class Connector:
        def fetch(self):
            calls.append("fetch")
            raise AssertionError("admin request must not fetch a source")

    from app.internships.catalog import SourceDefinition

    source = SourceDefinition(
        source_id="greenhouse",
        display_name="Greenhouse",
        source_kind="official_api",
        allowed_hosts={"boards-api.greenhouse.io"},
        boards=["example"],
    )
    service = InternshipService(
        store,
        sources=[source],
        connector_factory=lambda _: Connector(),
    )
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: AuthUser(
        user_id="admin",
        username="admin",
        role="admin",
    )
    app.dependency_overrides[get_internship_service] = lambda: service
    api = TestClient(app)

    response = api.post("/api/v1/internships/admin/sync")

    assert response.status_code == 202
    assert response.json()["queued"] == ["greenhouse"]
    assert calls == []
    assert store.claim_queued_sources() == ["greenhouse"]


def test_preferences_round_trip_for_current_owner(tmp_path: Path) -> None:
    api, _ = client(tmp_path)
    payload = {
        "category_id": "computer",
        "major_detail": "\u8ba1\u7b97\u673a\u79d1\u5b66\u4e0e\u6280\u672f",
        "study_year": "\u5927\u4e8c",
        "skills": ["Python"],
        "roles": ["\u7b97\u6cd5"],
        "cities": ["\u5317\u4eac"],
        "remote_preference": "accepted",
        "salary_min": 200,
        "salary_period": "DAY",
        "duration_months_min": 3,
        "days_per_week_max": 4,
        "additional_notes": "\u6709 RAG \u9879\u76ee\u7ecf\u5386",
        "last_query": "\u5317\u4eac\u7b97\u6cd5\u5b9e\u4e60",
    }

    saved = api.put("/api/v1/internships/preferences", json=payload)
    loaded = api.get("/api/v1/internships/preferences")

    assert saved.status_code == 200
    assert loaded.status_code == 200
    assert loaded.json()["category_id"] == "computer"
    assert loaded.json()["skills"] == ["Python"]
    assert loaded.json()["cities"] == ["\u5317\u4eac"]


def test_categories_include_live_coverage_metadata(tmp_path: Path) -> None:
    api, _ = client(tmp_path)

    response = api.get("/api/v1/internships/categories")

    assert response.status_code == 200
    computer = response.json()["items"][0]
    assert computer["live_jobs"] == 1
    assert computer["sources"] == 1
    assert computer["companies"] == 1
    assert computer["requirements_completeness"] == 1.0
    assert computer["official_link_completeness"] == 1.0


def test_intent_parse_and_structured_ai_search_routes(tmp_path: Path) -> None:
    api, service = client(tmp_path)
    ai_service = InternshipAIService(service.store, complete=None)
    api.app.dependency_overrides[get_internship_ai] = lambda: ai_service

    parsed = api.post(
        "/api/v1/internships/intent/parse",
        json={"query": "\u6211\u662f\u5927\u4e8c\u8ba1\u79d1\uff0c\u60f3\u627e\u4e0a\u6d77\u7684 AI \u5b9e\u4e60\uff0c\u4f1a Python"},
    )

    assert parsed.status_code == 200
    body = parsed.json()
    assert body["intent"]["major_family_id"] == "computer"
    assert any(tag["type"] == "major" for tag in body["tags"])

    searched = api.post(
        "/api/v1/internships/ai/jobs",
        json=body["intent"],
    )

    assert searched.status_code == 200
    assert searched.json()["jobs"][0]["job_id"] == "job-1"
