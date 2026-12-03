from __future__ import annotations

from app.internships.scoring import JobPreferences, score_job


def job(**overrides):
    value = {
        "job_id": "job-1",
        "company": "星河智算",
        "title": "AI 应用开发实习生",
        "city": "上海",
        "remote_mode": "onsite_or_remote",
        "salary_min": 260,
        "salary_max": 350,
        "salary_period": "DAY",
        "duration_months": 3,
        "days_per_week": 4,
        "required_skills": ["Python", "RAG"],
        "preferred_skills": ["Agent"],
        "requirements_text": "熟悉 Python 和 RAG",
    }
    value.update(overrides)
    return value


def preferences(**overrides) -> JobPreferences:
    value = {
        "roles": ["AI 应用"],
        "cities": ["上海"],
        "remote_ok": True,
        "salary_min": 200,
        "salary_period": "DAY",
        "skills": ["Python", "RAG"],
        "preferred_skills": ["Agent"],
        "duration_months_min": 3,
        "days_per_week_max": 4,
    }
    value.update(overrides)
    return JobPreferences(**value)


def test_full_match_scores_high_and_exposes_weights() -> None:
    result = score_job(job(), preferences())

    assert result.score == 100
    assert result.label == "high"
    assert result.conflicts == []
    assert sum(result.component_scores.values()) == 100


def test_hard_salary_conflict_is_not_recommended() -> None:
    result = score_job(job(salary_min=150, salary_max=180), preferences())

    assert result.score == 0
    assert result.label == "incompatible"
    assert "salary_below_minimum" in result.conflicts


def test_unknown_salary_is_not_treated_as_match() -> None:
    result = score_job(
        job(salary_min=None, salary_max=None, salary_period=None),
        preferences(),
    )

    assert result.component_scores["salary"] == 0
    assert any(reason.code == "salary_unknown" for reason in result.reasons)
    assert result.coverage < 100


def test_missing_core_fields_are_information_insufficient() -> None:
    result = score_job(
        job(city=None, required_skills=[], requirements_text=None),
        preferences(),
    )

    assert result.label == "insufficient"
    assert result.score < 85


def test_excluded_role_is_hard_conflict() -> None:
    result = score_job(
        job(title="测试开发实习生"),
        preferences(excluded_roles=["测试"]),
    )

    assert result.label == "incompatible"
    assert "excluded_role" in result.conflicts
