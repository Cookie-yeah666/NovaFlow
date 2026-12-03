from __future__ import annotations

from app.internships.dedupe import DuplicateDecision, match_existing_job
from app.internships.models import InternshipJob, JobSourceLink
from app.internships.normalize import NormalizedPosting


def normalized(
    *,
    job_id: str,
    title: str = "AI 应用开发实习生",
    company: str = "星河智算",
    city: str = "上海",
    source_id: str = "greenhouse",
    source_job_id: str = "1",
    apply_url: str = "https://example.com/jobs/1",
) -> NormalizedPosting:
    job = InternshipJob(
        job_id=job_id,
        company=company,
        title=title,
        city=city,
        location_raw=city,
        status="live",
    )
    link = JobSourceLink(
        source_id=source_id,
        source_job_id=source_job_id,
        source_url=apply_url,
        apply_url=apply_url,
        last_seen_at="2026-12-02T00:00:00+00:00",
    )
    return NormalizedPosting(job=job, source_link=link, content_hash=job_id)


def test_same_apply_url_is_high_confidence_duplicate() -> None:
    candidate = normalized(job_id="new", source_id="lever", source_job_id="2")
    existing = normalized(job_id="existing")

    decision = match_existing_job(candidate, [existing])

    assert decision.kind == "merge_candidate"
    assert decision.matched_job_id == "existing"
    assert "apply_url" in decision.evidence


def test_same_title_in_different_city_is_not_merged() -> None:
    candidate = normalized(
        job_id="new",
        source_id="lever",
        source_job_id="2",
        city="北京",
        apply_url="https://example.com/jobs/2",
    )
    existing = normalized(job_id="existing", city="上海")

    decision = match_existing_job(candidate, [existing])

    assert decision.kind == "distinct"
    assert decision.matched_job_id is None


def test_same_title_without_location_requires_review() -> None:
    candidate = normalized(
        job_id="new",
        city="",
        source_id="lever",
        source_job_id="2",
        apply_url="https://example.com/jobs/2",
    )
    existing = normalized(job_id="existing", city="")

    decision = match_existing_job(candidate, [existing])

    assert decision.kind == "review_candidate"
    assert decision.matched_job_id == "existing"
