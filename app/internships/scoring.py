from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field


class JobPreferences(BaseModel):
    roles: list[str] = Field(default_factory=list)
    cities: list[str] = Field(default_factory=list)
    remote_ok: bool = True
    salary_min: float | None = None
    salary_period: Literal["HOUR", "DAY", "WEEK", "MONTH", "YEAR"] = "DAY"
    skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    duration_months_min: int | None = None
    days_per_week_max: int | None = None
    excluded_roles: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class ScoreReason:
    code: str
    text: str


@dataclass
class JobScore:
    score: int
    coverage: int
    label: Literal["high", "medium", "partial", "low", "insufficient", "incompatible"]
    reasons: list[ScoreReason] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    component_scores: dict[str, int] = field(default_factory=dict)


def _words(value: str) -> set[str]:
    return set(re.findall(r"[a-z0-9+#]+", value.casefold()))


def _skill_match(user_skills: list[str], job_skills: list[str]) -> tuple[int, int]:
    if not user_skills:
        return 0, 0
    wanted = {skill.casefold() for skill in user_skills}
    matches = {skill for skill in job_skills if skill.casefold() in wanted}
    return len(matches), len(job_skills)


def score_job(job: dict, preferences: JobPreferences) -> JobScore:
    conflicts: list[str] = []
    reasons: list[ScoreReason] = []
    title = str(job.get("title") or "")
    title_lower = title.casefold()
    if any(
        excluded.casefold() in title_lower
        for excluded in preferences.excluded_roles
        if excluded.strip()
    ):
        conflicts.append("excluded_role")

    salary_value = job.get("salary_min")
    if (
        preferences.salary_min is not None
        and salary_value is not None
        and float(salary_value) < preferences.salary_min
    ):
        conflicts.append("salary_below_minimum")
    if (
        preferences.duration_months_min is not None
        and job.get("duration_months") is not None
        and int(job["duration_months"]) < preferences.duration_months_min
    ):
        conflicts.append("duration_too_short")
    if (
        preferences.days_per_week_max is not None
        and job.get("days_per_week") is not None
        and int(job["days_per_week"]) > preferences.days_per_week_max
    ):
        conflicts.append("too_many_days")
    city = str(job.get("city") or "")
    if (
        preferences.cities
        and city
        and city not in preferences.cities
        and not (job.get("remote_mode") in {"remote", "onsite_or_remote"} and preferences.remote_ok)
    ):
        conflicts.append("city_outside_preference")

    components = {
        "role": 0,
        "required_skills": 0,
        "preferred_skills": 0,
        "location": 0,
        "salary": 0,
        "availability": 0,
    }
    coverage = 0

    if title:
        coverage += 25
        title_words = _words(title)
        best = 0.0
        for role in preferences.roles:
            role_words = _words(role)
            if role.casefold() in title_lower:
                best = 1.0
            elif role_words:
                best = max(best, len(role_words & title_words) / len(role_words))
        components["role"] = round(25 * best)
        if best:
            reasons.append(ScoreReason("role_match", f"岗位方向匹配 {round(best * 100)}%"))

    required_skills = job.get("required_skills") or []
    if required_skills:
        coverage += 30
        matched, total = _skill_match(preferences.skills, required_skills)
        components["required_skills"] = round(30 * (matched / total if total else 0))
        if matched:
            reasons.append(
                ScoreReason("required_skills_match", f"明确匹配 {matched}/{total} 项硬性技能")
            )

    preferred_skills = job.get("preferred_skills") or []
    if preferred_skills:
        coverage += 10
        matched, total = _skill_match(preferences.preferred_skills, preferred_skills)
        components["preferred_skills"] = round(10 * (matched / total if total else 0))

    if city or job.get("remote_mode") in {"remote", "onsite_or_remote"}:
        coverage += 15
        if city and city in preferences.cities:
            components["location"] = 15
        elif job.get("remote_mode") in {"remote", "onsite_or_remote"} and preferences.remote_ok:
            components["location"] = 12

    if salary_value is not None:
        coverage += 10
        if preferences.salary_min is None or float(salary_value) >= preferences.salary_min:
            components["salary"] = 10
    else:
        reasons.append(ScoreReason("salary_unknown", "薪资未说明，未计入匹配分"))

    if job.get("duration_months") is not None or job.get("days_per_week") is not None:
        coverage += 10
        duration_ok = (
            preferences.duration_months_min is None
            or job.get("duration_months") is None
            or int(job["duration_months"]) >= preferences.duration_months_min
        )
        days_ok = (
            preferences.days_per_week_max is None
            or job.get("days_per_week") is None
            or int(job["days_per_week"]) <= preferences.days_per_week_max
        )
        components["availability"] = 10 if duration_ok and days_ok else 0

    score = sum(components.values())
    if conflicts:
        return JobScore(
            score=0,
            coverage=coverage,
            label="incompatible",
            reasons=reasons,
            conflicts=conflicts,
            component_scores=components,
        )
    core_missing = not title or not required_skills or not city
    if core_missing or coverage < 60:
        label = "insufficient"
        score = min(score, 69)
    elif score >= 85:
        label = "high"
    elif score >= 70:
        label = "medium"
    elif score >= 50:
        label = "partial"
    else:
        label = "low"
    return JobScore(
        score=score,
        coverage=coverage,
        label=label,
        reasons=reasons,
        conflicts=conflicts,
        component_scores=components,
    )
