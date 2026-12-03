from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field


VerificationStatus = Literal["live", "stale", "closed", "unverified"]
RemoteMode = Literal["onsite", "remote", "hybrid", "onsite_or_remote", "unknown"]
SalaryPeriod = Literal["HOUR", "DAY", "WEEK", "MONTH", "YEAR"]


class JobLocation(BaseModel):
    raw: str
    city: str | None = None
    province: str | None = None
    country: str | None = None
    remote_mode: RemoteMode = "unknown"


class JobSkill(BaseModel):
    name: str
    requirement: Literal["required", "preferred", "unspecified"] = "required"
    evidence: str = ""


class JobSourceLink(BaseModel):
    source_id: str
    source_job_id: str
    source_kind: str = "official_api"
    source_url: str
    apply_url: str
    salary_raw: str | None = None
    requirements_text: str | None = None
    description_excerpt: str | None = None
    posted_at: str | None = None
    last_seen_at: str
    verification_status: VerificationStatus = "live"
    content_hash: str = ""
    raw: dict = Field(default_factory=dict)


class InternshipJob(BaseModel):
    job_id: str
    category_id: str = "computer"
    company: str
    title: str
    location_raw: str | None = None
    city: str | None = None
    province: str | None = None
    country: str | None = None
    remote_mode: RemoteMode = "unknown"
    locations: list[JobLocation] = Field(default_factory=list)
    salary_raw: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: SalaryPeriod | None = None
    monthly_min: float | None = None
    monthly_max: float | None = None
    duration_raw: str | None = None
    duration_months: int | None = None
    days_per_week: int | None = None
    start_date_raw: str | None = None
    deadline: str | None = None
    education: str | None = None
    graduation_years: list[str] = Field(default_factory=list)
    requirements_text: str | None = None
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    description_excerpt: str | None = None
    published_at: str | None = None
    first_seen_at: str = Field(
        default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds")
    )
    last_seen_at: str = Field(
        default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds")
    )
    status: VerificationStatus = "live"
    source_links: list[JobSourceLink] = Field(default_factory=list)


class JobFilters(BaseModel):
    query: str = ""
    category_id: str = "computer"
    city: str | None = None
    cities: list[str] = Field(default_factory=list)
    remote_only: bool = False
    salary_min: float | None = None
    salary_period: SalaryPeriod = "DAY"
    duration_months_min: int | None = None
    days_per_week_max: int | None = None
    required_skills: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    include_stale: bool = False
    include_closed: bool = False
    sort: Literal["match", "newest", "salary"] = "newest"


class JobPage(BaseModel):
    items: list[dict] = Field(default_factory=list)
    total: int = 0
    limit: int = 20
    offset: int = 0
    last_refreshed_at: str | None = None
    cache_state: Literal["fresh", "cached", "empty"] = "fresh"
    source_summary: dict = Field(default_factory=dict)


class SavedJob(BaseModel):
    owner_id: str
    job_id: str
    saved_at: str
    note: str = ""


class InternshipPreferences(BaseModel):
    category_id: str = "computer"
    major_detail: str = ""
    study_year: str = ""
    skills: list[str] = Field(default_factory=list)
    roles: list[str] = Field(default_factory=list)
    cities: list[str] = Field(default_factory=list)
    remote_preference: Literal["any", "accepted", "required"] = "any"
    salary_min: float | None = None
    salary_period: SalaryPeriod = "DAY"
    duration_months_min: int | None = None
    days_per_week_max: int | None = None
    additional_notes: str = ""
    last_query: str = ""
    updated_at: str | None = None
