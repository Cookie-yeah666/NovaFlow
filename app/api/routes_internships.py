from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.deps import get_internship_ai, get_internship_service
from app.internships.ai import InternshipAIService, InternshipIntent
from app.internships.models import InternshipPreferences, JobFilters
from app.internships.service import InternshipService

router = APIRouter(prefix="/internships", tags=["Internships"])


class AISearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)


def _service() -> InternshipService:
    return get_internship_service()


@router.get("/categories")
def categories(
    _user: AuthUser = Depends(get_current_user),
    service: InternshipService = Depends(get_internship_service),
) -> dict:
    return {"items": service.categories()}


@router.get("/preferences")
def get_preferences(
    user: AuthUser = Depends(get_current_user),
    service: InternshipService = Depends(get_internship_service),
) -> dict:
    preferences = service.store.get_preferences(user.user_id)
    return (preferences or InternshipPreferences()).model_dump()


@router.put("/preferences")
def save_preferences(
    payload: InternshipPreferences,
    user: AuthUser = Depends(get_current_user),
    service: InternshipService = Depends(get_internship_service),
) -> dict:
    saved = service.store.save_preferences(user.user_id, payload)
    return saved.model_dump()


@router.get("/jobs")
def jobs(
    q: str = Query(default="", max_length=120),
    category_id: str = "computer",
    city: str | None = Query(default=None, max_length=80),
    salary_min: float | None = Query(default=None, ge=0, le=1_000_000),
    salary_period: Literal["HOUR", "DAY", "WEEK", "MONTH", "YEAR"] = "DAY",
    remote: bool = False,
    duration_months_min: int | None = Query(default=None, ge=0, le=36),
    days_per_week_max: int | None = Query(default=None, ge=1, le=7),
    skill: list[str] = Query(default=[]),
    include_stale: bool = False,
    include_closed: bool = False,
    sort: Literal["match", "newest", "salary"] = "newest",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _user: AuthUser = Depends(get_current_user),
    service: InternshipService = Depends(get_internship_service),
) -> dict:
    page = service.store.search(
        JobFilters(
            query=q,
            category_id=category_id,
            city=city,
            remote_only=remote,
            salary_min=salary_min,
            salary_period=salary_period,
            duration_months_min=duration_months_min,
            days_per_week_max=days_per_week_max,
            required_skills=skill,
            include_stale=include_stale,
            include_closed=include_closed,
            sort=sort,
        ),
        limit=limit,
        offset=offset,
    )
    return page.model_dump()


@router.get("/jobs/{job_id}")
def job_detail(
    job_id: str,
    _user: AuthUser = Depends(get_current_user),
    service: InternshipService = Depends(get_internship_service),
) -> dict:
    job = service.store.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="岗位不存在")
    return job


@router.post("/jobs/{job_id}/save")
def save_job(
    job_id: str,
    user: AuthUser = Depends(get_current_user),
    service: InternshipService = Depends(get_internship_service),
) -> dict:
    try:
        return service.store.save_job(user.user_id, job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="岗位不存在") from exc


@router.delete("/jobs/{job_id}/save")
def remove_saved_job(
    job_id: str,
    user: AuthUser = Depends(get_current_user),
    service: InternshipService = Depends(get_internship_service),
) -> dict:
    return {
        "removed": service.store.remove_saved_job(user.user_id, job_id),
        "job_id": job_id,
    }


@router.get("/saved")
def saved_jobs(
    user: AuthUser = Depends(get_current_user),
    service: InternshipService = Depends(get_internship_service),
) -> dict:
    return {"items": service.store.list_saved_jobs(user.user_id)}


@router.post("/intent/parse")
def parse_intent(
    payload: AISearchRequest,
    user: AuthUser = Depends(get_current_user),
    ai: InternshipAIService = Depends(get_internship_ai),
) -> dict:
    result = ai.parse_intent(user.user_id, payload.query)
    return {
        "intent": result.intent.model_dump(),
        "tags": ai.tags(result.intent),
        "mode": result.mode,
        "warning": result.warning,
    }


@router.post("/ai/jobs")
def ai_jobs(
    payload: InternshipIntent,
    user: AuthUser = Depends(get_current_user),
    ai: InternshipAIService = Depends(get_internship_ai),
) -> dict:
    result = ai.search_intent(user.user_id, payload)
    return {
        "intent": result.intent.model_dump(),
        "tags": ai.tags(result.intent),
        "jobs": result.jobs,
        "mode": result.mode,
        "warning": result.warning,
    }


@router.post("/ai/search")
def ai_search(
    payload: AISearchRequest,
    user: AuthUser = Depends(get_current_user),
    ai: InternshipAIService = Depends(get_internship_ai),
) -> dict:
    result = ai.search(user.user_id, payload.query)
    return {
        "intent": result.intent.model_dump(),
        "jobs": result.jobs,
        "mode": result.mode,
        "warning": result.warning,
    }


@router.get("/sources")
def sources(
    _user: AuthUser = Depends(get_current_user),
    service: InternshipService = Depends(get_internship_service),
) -> dict:
    return {"items": service.source_health()}


@router.post("/admin/sync", status_code=202)
def admin_sync(
    user: AuthUser = Depends(get_current_user),
    service: InternshipService = Depends(get_internship_service),
) -> dict:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="仅管理员可触发同步")
    queued = service.enqueue_sync_all(requested_by=user.user_id)
    return {
        "accepted": True,
        "queued": queued,
    }
