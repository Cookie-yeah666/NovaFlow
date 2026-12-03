from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from app.internships.normalize import NormalizedPosting


@dataclass(frozen=True)
class DuplicateDecision:
    kind: Literal["merge_candidate", "review_candidate", "distinct"]
    matched_job_id: str | None
    confidence: float
    evidence: list[str] = field(default_factory=list)


def _text(value: str | None) -> str:
    return re.sub(r"[\W_]+", "", (value or "").casefold())


def match_existing_job(
    candidate: NormalizedPosting,
    existing: list[NormalizedPosting],
) -> DuplicateDecision:
    for item in existing:
        if item.job.job_id == candidate.job.job_id:
            return DuplicateDecision(
                "merge_candidate",
                item.job.job_id,
                1.0,
                ["canonical_job_id"],
            )
        if (
            item.source_link.source_id == candidate.source_link.source_id
            and item.source_link.source_job_id == candidate.source_link.source_job_id
        ):
            return DuplicateDecision(
                "merge_candidate",
                item.job.job_id,
                1.0,
                ["source_job_id"],
            )
        if item.source_link.apply_url == candidate.source_link.apply_url:
            return DuplicateDecision(
                "merge_candidate",
                item.job.job_id,
                1.0,
                ["apply_url"],
            )
        if (
            _text(item.job.company) == _text(candidate.job.company)
            and _text(item.job.title) == _text(candidate.job.title)
        ):
            old_city = _text(item.job.city)
            new_city = _text(candidate.job.city)
            if old_city and new_city and old_city != new_city:
                continue
            kind = "review_candidate" if not old_city or not new_city else "merge_candidate"
            return DuplicateDecision(
                kind,
                item.job.job_id,
                0.78 if kind == "merge_candidate" else 0.58,
                ["company_title", "city_equal" if old_city == new_city else "city_unknown"],
            )
    return DuplicateDecision("distinct", None, 0.0, [])
