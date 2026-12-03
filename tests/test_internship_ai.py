from __future__ import annotations

import json
from pathlib import Path

from app.internships.ai import InternshipAIService, InternshipIntent
from app.learning.service import LearningService
from app.internships.store import InternshipStore
from tests.test_internship_api import insert_job


class FakeCompleter:
    def __init__(self, outputs: list[str]) -> None:
        self.outputs = outputs
        self.calls: list[list[dict[str, str]]] = []

    def __call__(self, owner_id, messages, *, max_tokens=1200, timeout_seconds=60.0) -> str:
        self.calls.append(messages)
        return self.outputs.pop(0)


def test_learning_service_complete_uses_active_credentials(monkeypatch) -> None:
    service = object.__new__(LearningService)
    monkeypatch.setattr(
        service,
        "credentials",
        lambda owner_id: {
            "base_url": "https://example.com",
            "api_key": "secret",
            "model": "test-model",
        },
    )
    monkeypatch.setattr(
        service,
        "_chat",
        lambda credentials, messages, max_tokens, timeout_seconds: "ok",
    )

    assert service.complete("user-a", [{"role": "user", "content": "hi"}]) == "ok"


def test_ai_parses_valid_chinese_intent(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    intent = InternshipIntent(
        major_family_id="computer",
        major_detail="\u8ba1\u7b97\u673a\u79d1\u5b66\u4e0e\u6280\u672f",
        study_year="\u5927\u4e8c",
        roles=["AI 应用"],
        cities=["上海"],
        remote=True,
        salary_min=200,
        salary_period="DAY",
        duration_months_min=3,
        skills=["Python", "FastAPI", "RAG"],
        excluded_roles=["测试"],
    )
    completer = FakeCompleter([intent.model_dump_json()])
    service = InternshipAIService(store, complete=completer)

    result = service.parse_intent("user-a", "上海 AI 应用实习，会 Python，200/天，3个月")

    assert result.intent == intent
    assert result.mode == "ai"
    assert "major_family_id" in completer.calls[0][0]["content"]
    assert "study_year" in completer.calls[0][0]["content"]


def test_invalid_model_json_falls_back_to_rule_parser(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    service = InternshipAIService(
        store,
        complete=FakeCompleter(["not json"]),
    )

    result = service.parse_intent(
        "user-a",
        "我在上海或远程，想做 AI 应用，会 Python 和 RAG，日薪至少 200，至少 3 个月，不要测试",
    )

    assert result.mode == "rules"
    assert "上海" in result.intent.cities
    assert result.intent.remote is True
    assert result.intent.salary_min == 200
    assert result.intent.duration_months_min == 3
    assert result.intent.excluded_roles == ["测试"]


def test_search_removes_fabricated_job_ids(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    insert_job(store)
    intent = InternshipIntent(
        roles=["AI 应用"],
        cities=["上海"],
        remote=True,
        salary_min=200,
        skills=["Python", "RAG"],
    )
    completer = FakeCompleter(
        [
            intent.model_dump_json(),
            json.dumps({"job_ids": ["made-up", "job-1"]}),
        ]
    )
    service = InternshipAIService(store, complete=completer)

    result = service.search("user-a", "上海 AI 应用实习，Python 和 RAG")

    assert [item["job_id"] for item in result.jobs] == ["job-1"]
    assert all(item["job_id"] != "made-up" for item in result.jobs)
    assert result.warning is None


def test_search_without_model_returns_rule_filtered_jobs(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    insert_job(store)
    service = InternshipAIService(store, complete=None)

    result = service.search("user-a", "上海 AI 应用实习，Python，日薪 200")

    assert result.mode == "rules"
    assert result.jobs[0]["job_id"] == "job-1"
    assert result.warning == "AI 暂不可用，已使用规则筛选"


def test_city_or_remote_is_not_treated_as_city_and_remote(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    insert_job(store)
    remote_only = {
        **store.get_job("job-1"),
        "job_id": "job-remote",
        "company": "远程科技",
        "title": "远程 AI 实习生",
        "city": "北京",
        "location_raw": "远程",
        "remote_mode": "remote",
        "source_links": [],
    }
    store.upsert_job(
        remote_only,
        {
            "source_id": "lever",
            "source_job_id": "remote",
            "source_kind": "official_api",
            "source_url": "https://example.com/remote",
            "apply_url": "https://example.com/remote",
            "last_seen_at": "2026-12-02T00:00:00+00:00",
        },
    )
    service = InternshipAIService(store, complete=None)

    result = service.search("user-a", "上海或远程 AI 实习，Python，日薪 200")

    assert {item["job_id"] for item in result.jobs} == {"job-1", "job-remote"}
    assert any(item["remote_mode"] == "remote" for item in result.jobs)


def test_rule_intent_understands_major_and_study_year(tmp_path: Path) -> None:
    service = InternshipAIService(
        InternshipStore(tmp_path / "internships.db"),
        complete=None,
    )

    result = service.parse_intent(
        "user-a",
        "\u6211\u662f\u5927\u4e8c\u8ba1\u79d1\uff0c\u4f1a Python\uff0c\u60f3\u627e\u5317\u4eac\u7684\u7b97\u6cd5\u5b9e\u4e60",
    )

    assert result.intent.major_family_id == "computer"
    assert result.intent.major_detail
    assert result.intent.study_year == "\u5927\u4e8c"
    assert result.intent.roles == ["\u7b97\u6cd5"]


def test_intent_tags_are_structured_and_removable(tmp_path: Path) -> None:
    service = InternshipAIService(
        InternshipStore(tmp_path / "internships.db"),
        complete=None,
    )
    intent = InternshipIntent(
        major_family_id="computer",
        cities=["\u5317\u4eac"],
        skills=["Python"],
        roles=["\u7b97\u6cd5"],
    )

    tags = service.tags(intent)

    assert {tag["type"] for tag in tags} >= {
        "major",
        "city",
        "skill",
        "role",
    }
    assert all(tag["removable"] for tag in tags if tag["type"] != "major")
    salary_tags = service.tags(
        InternshipIntent(salary_min=200, salary_period="DAY")
    )
    assert next(
        tag for tag in salary_tags if tag["type"] == "salary"
    )["label"] == "\u2265 200 \u5143/\u5929"


def test_structured_search_uses_major_category(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    insert_job(store)
    finance_job = {
        **store.get_job("job-1"),
        "job_id": "finance-job",
        "category_id": "finance",
        "title": "\u91d1\u878d\u5206\u6790\u5b9e\u4e60\u751f",
        "company": "\u91d1\u878d\u79d1\u6280",
        "source_links": [],
        "required_skills": [],
        "preferred_skills": [],
    }
    store.upsert_job(
        finance_job,
        {
            "source_id": "greenhouse",
            "source_job_id": "finance",
            "source_kind": "official_api",
            "source_url": "https://example.com/finance",
            "apply_url": "https://example.com/finance",
            "last_seen_at": "2026-12-02T00:00:00+00:00",
        },
    )
    service = InternshipAIService(store, complete=None)

    result = service.search_intent(
        "user-a",
        InternshipIntent(
            major_family_id="finance",
            roles=["\u5206\u6790"],
        ),
    )

    assert [item["job_id"] for item in result.jobs] == ["finance-job"]


def test_structured_search_matches_any_requested_city(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    insert_job(store)
    shenzhen_job = {
        **store.get_job("job-1"),
        "job_id": "shenzhen-job",
        "company": "\u6df1\u5733\u79d1\u6280",
        "city": "\u6df1\u5733",
        "location_raw": "\u6df1\u5733",
        "locations": [
            {
                "raw": "\u6df1\u5733",
                "city": "\u6df1\u5733",
                "province": "\u5e7f\u4e1c",
                "country": "CN",
                "remote_mode": "unknown",
            }
        ],
        "source_links": [],
    }
    store.upsert_job(
        shenzhen_job,
        {
            "source_id": "greenhouse",
            "source_job_id": "shenzhen",
            "source_kind": "official_api",
            "source_url": "https://example.com/shenzhen",
            "apply_url": "https://example.com/shenzhen",
            "last_seen_at": "2026-12-02T00:00:00+00:00",
        },
    )
    service = InternshipAIService(store, complete=None)

    result = service.search_intent(
        "user-a",
        InternshipIntent(
            major_family_id="computer",
            cities=["\u4e0a\u6d77", "\u6df1\u5733"],
            roles=["AI \u5e94\u7528"],
        ),
    )

    assert {item["job_id"] for item in result.jobs} == {
        "job-1",
        "shenzhen-job",
    }


def test_category_classifier_can_produce_electronics_and_mechanical() -> None:
    from app.internships.filters import posting_category
    from app.internships.sources.base import RawPosting

    base = {
        "source_id": "test",
        "source_job_id": "1",
        "company": "Example",
        "source_url": "https://example.com/1",
        "apply_url": "https://example.com/1",
    }

    assert posting_category(
        RawPosting(
            **base,
            title="\u5d4c\u5165\u5f0f\u8f6f\u4ef6\u5b9e\u4e60\u751f",
        )
    ) == "electronics"
    assert posting_category(
        RawPosting(
            **base,
            title="\u673a\u68b0\u8bbe\u8ba1\u5b9e\u4e60\u751f",
        )
    ) == "mechanical"
