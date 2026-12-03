from __future__ import annotations

from decimal import Decimal

from app.internships.catalog import SourceDefinition
from app.internships.normalize import (
    extract_skills,
    normalize_posting,
    parse_salary,
)
from app.internships.sources.base import RawPosting


def test_day_rate_preserves_raw_and_derives_monthly_equivalent() -> None:
    salary = parse_salary("260-350元/天")

    assert salary.raw == "260-350元/天"
    assert salary.min == Decimal("260")
    assert salary.max == Decimal("350")
    assert salary.period == "DAY"
    assert salary.monthly_min == Decimal("5655.00")


def test_negotiable_salary_is_not_numeric() -> None:
    salary = parse_salary("面议")

    assert salary.min is None
    assert salary.max is None
    assert salary.monthly_min is None


def test_normalizes_each_city_in_multi_location_posting() -> None:
    source = SourceDefinition(
        source_id="jd",
        display_name="JD",
        source_kind="official_api",
        allowed_hosts={"campus.jd.com"},
        boards=["internship"],
    )
    raw = RawPosting(
        source_id="jd",
        source_job_id="multi-city",
        company="Example",
        title="Backend Intern",
        source_url="https://example.com/multi-city",
        apply_url="https://example.com/multi-city",
        location_raw="\u5e7f\u4e1c\u7701-\u6df1\u5733\u5e02 / \u5317\u4eac\u5e02-\u5317\u4eac\u5e02",
    )

    normalized = normalize_posting(raw, source)

    assert [location.city for location in normalized.job.locations] == [
        "\u6df1\u5733",
        "\u5317\u4eac",
    ]

    district_raw = raw.model_copy(
        update={
            "location_raw": (
                "\u4e0a\u6d77\u5e02-\u6d66\u4e1c\u65b0\u533a / "
                "\u6c5f\u82cf\u7701-\u5357\u4eac\u5e02-\u96e8\u82b1\u53f0\u533a"
            )
        }
    )
    district_locations = normalize_posting(district_raw, source).job.locations

    assert [location.city for location in district_locations] == [
        "\u4e0a\u6d77",
        "\u5357\u4eac",
    ]


def test_required_and_preferred_skills_keep_wording() -> None:
    required, preferred = extract_skills(
        "必须熟悉Python和FastAPI；有RAG项目经验优先。"
    )

    assert required == ["Python", "FastAPI"]
    assert preferred == ["RAG"]


def test_normalize_posting_preserves_source_and_location() -> None:
    source = SourceDefinition(
        source_id="greenhouse",
        display_name="Greenhouse",
        source_kind="official_api",
        allowed_hosts={"boards-api.greenhouse.io"},
        boards=["example"],
    )
    raw = RawPosting(
        source_id="greenhouse",
        source_job_id="123",
        company="星河智算",
        title="AI 应用开发实习生",
        source_url="https://boards.greenhouse.io/example/jobs/123",
        apply_url="https://boards.greenhouse.io/example/jobs/123",
        location_raw="上海 / 远程",
        salary_raw="260-350元/天",
        requirements_text="熟悉 Python；RAG 项目经验优先。每周4天，至少3个月。",
        description_excerpt="参与企业知识库问答产品。",
        posted_at_raw="2026-12-01T08:00:00Z",
    )

    normalized = normalize_posting(raw, source)

    assert normalized.job.category_id == "computer"
    assert normalized.job.city == "上海"
    assert normalized.job.remote_mode == "onsite_or_remote"
    assert normalized.job.days_per_week == 4
    assert normalized.job.duration_months == 3
    assert normalized.job.required_skills == ["Python"]
    assert normalized.job.salary_raw == "260-350元/天"
    assert normalized.source_link.source_job_id == "123"


def test_salary_range_without_max_keeps_single_value() -> None:
    salary = parse_salary("200元/天")

    assert salary.min == Decimal("200")
    assert salary.max == Decimal("200")
    assert salary.monthly_min == Decimal("4350.00")


def test_empty_salary_is_unknown() -> None:
    lost = parse_salary("")

    assert lost.raw is None
    assert lost.period is None
    assert lost.min is None
