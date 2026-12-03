from __future__ import annotations

from pathlib import Path

from app.internships.models import InternshipPreferences, JobFilters
from app.internships.store import InternshipStore


def fixture_job(
    *,
    salary_raw: str = "260-350元/天",
    salary_min: int | None = 260,
) -> dict:
    return {
        "job_id": "job-1",
        "category_id": "computer",
        "company": "星河智算",
        "title": "AI 应用开发实习生",
        "location_raw": "上海 / 远程",
        "city": "上海",
        "remote_mode": "onsite_or_remote",
        "salary_raw": salary_raw,
        "salary_min": salary_min,
        "salary_max": 350 if salary_min is not None else None,
        "salary_currency": "CNY" if salary_min is not None else None,
        "salary_period": "DAY" if salary_min is not None else None,
        "duration_raw": "3-6 个月",
        "duration_months": 3,
        "days_per_week": 4,
        "start_date_raw": "尽快到岗",
        "education": "本科及以上",
        "graduation_years": ["2027"],
        "requirements_text": "熟悉 Python；RAG 项目经验优先",
        "required_skills": ["Python"],
        "preferred_skills": ["RAG"],
        "description_excerpt": "参与企业知识库问答产品。",
        "published_at": "2026-12-01T08:00:00+00:00",
        "status": "live",
    }


def source_link() -> dict:
    return {
        "source_id": "greenhouse",
        "source_job_id": "123",
        "source_kind": "official_api",
        "source_url": "https://boards.greenhouse.io/example/jobs/123",
        "apply_url": "https://boards.greenhouse.io/example/jobs/123",
        "salary_raw": "260-350元/天",
        "requirements_text": "熟悉 Python；RAG 项目经验优先",
        "description_excerpt": "参与企业知识库问答产品。",
        "posted_at": "2026-12-01T08:00:00+00:00",
        "last_seen_at": "2026-12-02T00:00:00+00:00",
        "verification_status": "live",
        "content_hash": "hash-1",
        "raw": {},
    }


def insert_job(store: InternshipStore, job_id: str) -> None:
    job = fixture_job()
    job["job_id"] = job_id
    link = source_link()
    link["source_job_id"] = job_id
    store.upsert_job(job, link)


def test_raw_salary_is_preserved_and_unknown_remains_null(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    job = fixture_job(salary_raw="面议", salary_min=None)
    link = source_link()
    link["salary_raw"] = "面议"

    store.upsert_job(job, link)

    stored = store.get_job("job-1")
    assert stored is not None
    assert stored["salary_raw"] == "面议"
    assert stored["salary_min"] is None
    assert stored["source_links"][0]["salary_raw"] == "面议"


def test_save_job_is_idempotent_and_owner_scoped(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    insert_job(store, "job-1")

    assert store.save_job("user-a", "job-1")["saved"] is True
    assert store.save_job("user-a", "job-1")["saved"] is True
    assert store.list_saved_jobs("user-a")[0]["job_id"] == "job-1"
    assert store.list_saved_jobs("user-b") == []


def test_search_applies_filters_and_preserves_job_shape(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    insert_job(store, "job-1")

    page = store.search(
        JobFilters(
            query="RAG",
            city="上海",
            salary_min=200,
            salary_period="DAY",
            remote_only=True,
            required_skills=["Python"],
        ),
        limit=20,
        offset=0,
    )

    assert page.total == 1
    assert page.items[0]["job_id"] == "job-1"
    assert page.items[0]["salary_raw"] == "260-350元/天"
    assert page.items[0]["required_skills"] == ["Python"]


def test_saving_closed_job_keeps_history_visible(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    insert_job(store, "job-1")
    store.save_job("user-a", "job-1")

    store.set_job_status("job-1", "closed")

    saved = store.list_saved_jobs("user-a")
    assert saved[0]["job_id"] == "job-1"
    assert saved[0]["status"] == "closed"


def test_remove_saved_job_is_owner_scoped(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    insert_job(store, "job-1")
    store.save_job("user-a", "job-1")

    assert store.remove_saved_job("user-b", "job-1") is False
    assert len(store.list_saved_jobs("user-a")) == 1
    assert store.remove_saved_job("user-a", "job-1") is True
    assert store.list_saved_jobs("user-a") == []


def test_fts_special_characters_do_not_raise(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    insert_job(store, "job-1")

    for query in ("C++", "(", "foo OR", '"python'):
        page = store.search(JobFilters(query=query), limit=20, offset=0)
        assert page.total >= 0


def test_punctuation_only_query_does_not_return_the_whole_catalog(
    tmp_path: Path,
) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    insert_job(store, "job-1")

    page = store.search(JobFilters(query="("), limit=20, offset=0)

    assert page.total == 0


def test_chinese_query_filters_without_database_specific_tokens(
    tmp_path: Path,
) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    insert_job(store, "job-1")

    page = store.search(
        JobFilters(query="项目经验"),
        limit=20,
        offset=0,
    )
    missing = store.search(
        JobFilters(query="不存在的岗位"),
        limit=20,
        offset=0,
    )

    assert page.total == 1
    assert page.items[0]["job_id"] == "job-1"
    assert missing.total == 0


def test_daily_salary_filter_compares_monthly_equivalents(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    monthly_job = fixture_job()
    monthly_job["job_id"] = "monthly"
    monthly_job["salary_raw"] = "4000元/月"
    monthly_job["salary_min"] = 4000
    monthly_job["salary_max"] = 4000
    monthly_job["salary_period"] = "MONTH"
    monthly_job["monthly_min"] = 4000
    monthly_job["monthly_max"] = 4000
    link = source_link()
    link["source_job_id"] = "monthly"
    store.upsert_job(monthly_job, link)

    page = store.search(
        JobFilters(salary_min=300, salary_period="DAY"),
        limit=20,
        offset=0,
    )

    assert page.total == 0


def test_city_filter_matches_secondary_location(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    job = fixture_job()
    job["locations"] = [
        {
            "raw": "\u5e7f\u4e1c\u7701-\u6df1\u5733\u5e02",
            "city": "\u6df1\u5733",
            "province": "\u5e7f\u4e1c",
            "country": "CN",
            "remote_mode": "unknown",
        },
        {
            "raw": "\u5317\u4eac\u5e02-\u5317\u4eac\u5e02",
            "city": "\u5317\u4eac",
            "province": "\u5317\u4eac",
            "country": "CN",
            "remote_mode": "unknown",
        },
    ]
    store.upsert_job(job, source_link())

    page = store.search(
        JobFilters(city="\u5317\u4eac"),
        limit=20,
        offset=0,
    )

    assert page.total == 1


def test_preferences_are_owner_scoped(tmp_path: Path) -> None:
    store = InternshipStore(tmp_path / "internships.db")
    preferences = InternshipPreferences(
        category_id="computer",
        major_detail="\u8ba1\u7b97\u673a\u79d1\u5b66\u4e0e\u6280\u672f",
        study_year="\u5927\u4e8c",
        skills=["Python"],
        roles=["\u7b97\u6cd5"],
        cities=["\u5317\u4eac"],
    )

    saved = store.save_preferences("user-a", preferences)

    assert saved.updated_at is not None
    assert store.get_preferences("user-a").skills == ["Python"]
    assert store.get_preferences("user-b") is None
