"""Growth archive API."""

from __future__ import annotations

import base64
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.deps import get_container


router = APIRouter(prefix="/growth", tags=["成长档案"])


def _owner(user: AuthUser) -> str:
    if user.role not in {"student", "admin"}:
        raise HTTPException(
            status_code=403,
            detail={"code": "growth_forbidden", "message": "成长档案仅学生/管理员可用"},
        )
    return user.student_id or user.username


class GoalCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    metric: Literal[
        "tasks_completed",
        "resources_read",
        "exercises_completed",
        "mistakes_fixed",
        "active_days",
        "focus_minutes",
        "knowledge_practice_count",
        "knowledge_review_count",
        "knowledge_mistake_fixes",
        "knowledge_accuracy",
    ]
    goal_kind: Literal["metric", "knowledge_process", "knowledge_ability"] = "metric"
    subject: str = Field(default="", max_length=120)
    knowledge_point: str = Field(default="", max_length=160)
    period_type: Literal["daily", "weekly", "monthly", "custom"]
    target_value: int = Field(ge=1, le=100000)
    min_samples: int = Field(default=0, ge=0, le=10000)
    capability_target: float = Field(default=0, ge=0, le=100)
    range_start: str | None = None
    range_end: str | None = None


class GoalUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    metric: Literal[
        "tasks_completed",
        "resources_read",
        "exercises_completed",
        "mistakes_fixed",
        "active_days",
        "focus_minutes",
        "knowledge_practice_count",
        "knowledge_review_count",
        "knowledge_mistake_fixes",
        "knowledge_accuracy",
    ] | None = None
    goal_kind: Literal["metric", "knowledge_process", "knowledge_ability"] | None = None
    subject: str | None = Field(default=None, max_length=120)
    knowledge_point: str | None = Field(default=None, max_length=160)
    period_type: Literal["daily", "weekly", "monthly", "custom"] | None = None
    target_value: int | None = Field(default=None, ge=1, le=100000)
    min_samples: int | None = Field(default=None, ge=0, le=10000)
    capability_target: float | None = Field(default=None, ge=0, le=100)
    range_start: str | None = None
    range_end: str | None = None
    status: Literal["active", "paused", "archived"] | None = None


class RecommendationUpdate(BaseModel):
    status: Literal["viewed", "deferred", "ignored"]


class ActionSelfReport(BaseModel):
    note: str = Field(min_length=1, max_length=1000)


class PortfolioAdd(BaseModel):
    source_module: Literal["library", "learning_course_materials", "science"]
    source_record_id: str = Field(min_length=1, max_length=160)
    display_title: str = Field(default="", max_length=160)
    description: str = Field(default="", max_length=800)
    related_task_id: str = Field(default="", max_length=120)


class PortfolioUpdate(BaseModel):
    display_title: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=800)
    related_task_id: str | None = Field(default=None, max_length=120)
    is_private: bool | None = None
    is_favorite: bool | None = None
    is_pinned: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=100000)


class PortfolioReorder(BaseModel):
    item_ids: list[str] = Field(min_length=1, max_length=500)


class SelfAssessmentCreate(BaseModel):
    subject: str = Field(min_length=1, max_length=120)
    knowledge_point: str = Field(min_length=1, max_length=160)
    assessment: Literal[
        "not_mastered",
        "learning",
        "basically_mastered",
        "mastered",
    ]
    note: str = Field(default="", max_length=1000)


class ReportCreate(BaseModel):
    report_type: Literal[
        "last_7_days",
        "last_30_days",
        "last_90_days",
        "weekly",
        "monthly",
        "custom",
    ]
    start: str | None = None
    end: str | None = None
    title: str = Field(default="", max_length=160)


class ReportUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    markdown: str | None = Field(default=None, min_length=1, max_length=200000)
    user_reflection: str | None = Field(default=None, max_length=20000)


class ReportExport(BaseModel):
    format: Literal["md", "pdf", "docx"] = "md"


@router.get("/dashboard", summary="成长总览")
def dashboard(
    range_key: str = Query(default="30", alias="range"),
    year: int | None = Query(default=None, ge=2000, le=2200),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    del year
    try:
        return get_container().growth.dashboard(_owner(user), range_key=range_key)
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "invalid_growth_range", "message": str(exc)},
        ) from exc


@router.get("/consistency/audit", summary="成长数据一致性对账")
def consistency_audit(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return get_container().growth.consistency_audit(_owner(user))


@router.get("/events", summary="学习足迹")
def events(
    preset: Literal["today", "yesterday", "7d", "30d", "year", "all", "custom"] = "30d",
    start: str | None = None,
    end: str | None = None,
    event_types: str = "",
    query: str = "",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().growth.events(
            _owner(user),
            preset=preset,
            start=start,
            end=end,
            event_types=[
                item.strip()
                for item in event_types.split(",")
                if item.strip()
            ],
            query=query,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "invalid_event_filter", "message": str(exc)},
        ) from exc


@router.get("/events/{event_id}", summary="学习活动详情")
def event_detail(
    event_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().growth.event_detail(_owner(user), event_id)
    except LookupError as exc:
        raise HTTPException(
            404,
            detail={"code": "learning_event_not_found", "message": str(exc)},
        ) from exc


@router.get("/events/{event_id}/locator", summary="学习活动原始记录定位")
def event_locator(
    event_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().growth.event_locator(_owner(user), event_id)
    except LookupError as exc:
        raise HTTPException(
            404,
            detail={"code": "learning_event_not_found", "message": str(exc)},
        ) from exc


@router.get("/metrics/{metric}", summary="统计指标下钻")
def metric_drilldown(
    metric: str,
    preset: Literal["today", "yesterday", "7d", "30d", "year", "all", "custom"] = "all",
    start: str | None = None,
    end: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().growth.metric_drilldown(
            _owner(user),
            metric,
            preset=preset,
            start=start,
            end=end,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "invalid_growth_metric", "message": str(exc)},
        ) from exc


@router.get("/calendar", summary="学习活跃日历")
def calendar(
    year: int = Query(ge=2000, le=2200),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return get_container().growth.calendar(_owner(user), year)


@router.get("/capabilities", summary="能力图谱")
def capabilities(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return get_container().growth.capabilities(_owner(user), refresh=True)


@router.get("/capabilities/trends", summary="知识点能力变化趋势")
def capability_trends(
    range_key: Literal["7", "30", "90", "all"] = Query(default="30", alias="range"),
    subject: str = "",
    point: str = "",
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return get_container().growth.capability_trends(
        _owner(user),
        range_key=range_key,
        subject=subject,
        point=point,
    )


@router.get("/self-assessments", summary="知识点用户自评历史")
def self_assessments(
    subject: str = "",
    point: str = "",
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return get_container().growth.self_assessments(
        _owner(user),
        subject=subject,
        knowledge_point=point,
    )


@router.post("/self-assessments", summary="新增知识点用户自评")
def save_self_assessment(
    payload: SelfAssessmentCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().growth.save_self_assessment(
            _owner(user),
            subject=payload.subject,
            knowledge_point=payload.knowledge_point,
            assessment=payload.assessment,
            note=payload.note,
        )
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "invalid_self_assessment", "message": str(exc)},
        ) from exc


@router.get("/achievements", summary="成就与经验值")
def achievements(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return get_container().growth.achievements(_owner(user))


@router.get("/recommendations", summary="基于真实证据的下一步学习建议")
def recommendations(
    limit: int = Query(default=3, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    include_dismissed: bool = False,
    include_obsolete: bool = False,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return get_container().growth.recommendations(
        _owner(user),
        limit=limit,
        offset=offset,
        include_dismissed=include_dismissed,
        include_obsolete=include_obsolete,
    )


@router.patch("/recommendations/{recommendation_id}", summary="更新学习建议状态")
def update_recommendation(
    recommendation_id: str,
    payload: RecommendationUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().growth.update_recommendation(
            _owner(user),
            recommendation_id,
            payload.status,
        )
    except LookupError as exc:
        raise HTTPException(
            404,
            detail={"code": "recommendation_not_found", "message": str(exc)},
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "invalid_recommendation_state", "message": str(exc)},
        ) from exc


@router.post("/recommendations/{recommendation_id}/action", summary="接受建议并开始学习行动")
def accept_recommendation(
    recommendation_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().growth.accept_recommendation(
            _owner(user),
            recommendation_id,
        )
    except LookupError as exc:
        raise HTTPException(
            404,
            detail={"code": "recommendation_not_found", "message": str(exc)},
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "recommendation_action_invalid", "message": str(exc)},
        ) from exc


@router.get("/actions", summary="学习行动与真实完成证据")
def list_actions(
    include_completed: bool = True,
    limit: int = Query(default=100, ge=1, le=500),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return get_container().growth.actions(
        _owner(user),
        include_completed=include_completed,
        limit=limit,
    )


@router.post("/actions/{action_id}/self-report", summary="单独记录行动自述结果")
def self_report_action(
    action_id: str,
    payload: ActionSelfReport,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().growth.self_report_action(
            _owner(user),
            action_id,
            payload.note,
        )
    except LookupError as exc:
        raise HTTPException(
            404,
            detail={"code": "learning_action_not_found", "message": str(exc)},
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "invalid_self_report", "message": str(exc)},
        ) from exc


@router.get("/goals", summary="成长目标")
def list_goals(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return get_container().growth.goals(_owner(user))


@router.post("/goals", summary="创建成长目标")
def create_goal(
    payload: GoalCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().growth.create_goal(
            _owner(user),
            payload.model_dump(),
        )
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "invalid_learning_goal", "message": str(exc)},
        ) from exc


@router.patch("/goals/{goal_id}", summary="修改成长目标")
def update_goal(
    goal_id: str,
    payload: GoalUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().growth.update_goal(
            _owner(user),
            goal_id,
            payload.model_dump(exclude_none=True),
        )
    except LookupError as exc:
        raise HTTPException(404, detail={"code": "goal_not_found", "message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "invalid_learning_goal", "message": str(exc)}) from exc


@router.delete("/goals/{goal_id}", summary="删除成长目标")
def delete_goal(
    goal_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, bool]:
    if not get_container().growth.delete_goal(_owner(user), goal_id):
        raise HTTPException(404, detail={"code": "goal_not_found", "message": "目标不存在"})
    return {"deleted": True}


@router.get("/goals/{goal_id}/history", summary="成长目标执行历史")
def goal_history(
    goal_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().growth.goal_history(_owner(user), goal_id)
    except LookupError as exc:
        raise HTTPException(
            404,
            detail={"code": "goal_not_found", "message": str(exc)},
        ) from exc


@router.get("/portfolio", summary="我的作品集")
def portfolio(
    preset: Literal["7d", "30d", "90d", "year", "all", "custom"] = "all",
    start: str | None = None,
    end: str | None = None,
    query: str = "",
    source_type: str = "",
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().growth.portfolio(
            _owner(user),
            preset=preset,
            start=start,
            end=end,
            query=query,
            source_type=source_type,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "invalid_portfolio_filter", "message": str(exc)},
        ) from exc


@router.post("/portfolio", summary="将原始成果加入作品集")
def add_portfolio(
    payload: PortfolioAdd,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().growth.add_to_portfolio(
            _owner(user),
            source_module=payload.source_module,
            source_record_id=payload.source_record_id,
            display_title=payload.display_title,
            description=payload.description,
            related_task_id=payload.related_task_id,
        )
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "portfolio_reference_invalid", "message": str(exc)},
        ) from exc


@router.post("/portfolio/reorder", summary="保存作品集自定义顺序")
def reorder_portfolio(
    payload: PortfolioReorder,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        item_ids = get_container().growth.reorder_portfolio(
            _owner(user),
            payload.item_ids,
        )
        return {"item_ids": item_ids, "saved": True}
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "invalid_portfolio_order", "message": str(exc)},
        ) from exc


@router.patch("/portfolio/{item_id}", summary="编辑作品集条目")
def update_portfolio(
    item_id: str,
    payload: PortfolioUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().growth.update_portfolio(
            _owner(user),
            item_id,
            payload.model_dump(exclude_none=True),
        )
    except LookupError as exc:
        raise HTTPException(
            404,
            detail={"code": "portfolio_item_not_found", "message": str(exc)},
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "portfolio_update_invalid", "message": str(exc)},
        ) from exc


@router.delete("/portfolio/{item_id}", summary="从作品集移除引用")
def delete_portfolio(
    item_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, bool]:
    if not get_container().growth.remove_portfolio(_owner(user), item_id):
        raise HTTPException(
            404,
            detail={"code": "portfolio_item_not_found", "message": "作品不存在"},
        )
    return {"deleted": True}


@router.get("/reports", summary="阶段报告")
def list_reports(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return get_container().growth.reports(
        _owner(user),
        limit=limit,
        offset=offset,
    )


@router.post("/reports/generate", summary="生成阶段报告")
def generate_report(
    payload: ReportCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().growth.generate_report(
            _owner(user),
            report_type=payload.report_type,
            start=payload.start,
            end=payload.end,
            title=payload.title,
        )
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "report_generation_failed", "message": str(exc)},
        ) from exc


@router.patch("/reports/{report_id}", summary="编辑阶段报告")
def update_report(
    report_id: str,
    payload: ReportUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return get_container().growth.update_report(
            _owner(user),
            report_id,
            payload.model_dump(exclude_none=True),
        )
    except LookupError as exc:
        raise HTTPException(
            404,
            detail={"code": "learning_report_not_found", "message": str(exc)},
        ) from exc


@router.delete("/reports/{report_id}", summary="删除阶段报告")
def delete_report(
    report_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, bool]:
    if not get_container().growth.delete_report(_owner(user), report_id):
        raise HTTPException(
            404,
            detail={"code": "learning_report_not_found", "message": "报告不存在"},
        )
    return {"deleted": True}


@router.post("/reports/{report_id}/export", summary="导出阶段报告")
def export_report(
    report_id: str,
    payload: ReportExport,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, str]:
    try:
        content, media_type, filename = get_container().growth.export_report(
            _owner(user),
            report_id,
            payload.format,
        )
    except LookupError as exc:
        raise HTTPException(
            404,
            detail={"code": "learning_report_not_found", "message": str(exc)},
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "report_export_failed", "message": str(exc)},
        ) from exc
    return {
        "filename": filename,
        "media_type": media_type,
        "content_base64": base64.b64encode(content).decode("ascii"),
    }
