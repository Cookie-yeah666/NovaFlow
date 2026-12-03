"""学习空间 API：专注、任务清单、错题本、日历与课程表。"""

from __future__ import annotations

import base64
import json
import re
from datetime import date, datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.deps import get_container
from app.learning.service import CourseConflictError

router = APIRouter(prefix="/learning", tags=["学习空间"])


def _owner(user: AuthUser) -> str:
    if user.role not in {"student", "admin"}:
        raise HTTPException(
            status_code=403,
            detail={"code": "learning_forbidden", "message": "学习空间仅学生/管理员可用"},
        )
    return user.student_id or user.username


def _sync_entity(
    owner: str,
    entity_type: str,
    entity: dict[str, Any],
    *,
    deleted_at: str = "",
) -> None:
    entity_id = str(entity.get("id") or "")
    if not entity_id:
        return
    marker = (
        deleted_at
        or entity.get("updated_at")
        or entity.get("created_at")
        or datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    get_container().sync.enqueue(
        owner_id=owner,
        entity_type=entity_type,
        entity_id=entity_id,
        payload={} if deleted_at else entity,
        idempotency_key=f"{entity_type}:{entity_id}:{marker}",
        deleted_at=deleted_at,
    )


class LibraryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    subject: str = Field(default="", max_length=30)


class TaskDraft(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    detail: str = ""
    duration_min: int = Field(default=60, ge=5, le=600)
    priority: Literal["high", "medium", "low", "none"] = "none"
    start_date: str | None = None
    due_date: str | None = None
    remind_at: str | None = None


class TaskBatch(BaseModel):
    tasks: list[TaskDraft]


class TaskPatch(BaseModel):
    title: str | None = None
    detail: str | None = None
    duration_min: int | None = Field(default=None, ge=5, le=600)
    priority: Literal["high", "medium", "low", "none"] | None = None
    start_date: str | None = None
    due_date: str | None = None
    remind_at: str | None = None
    status: Literal["pending", "completed"] | None = None
    actual_min: int | None = Field(default=None, ge=0)


class PlanRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    use_model: bool = False


class FocusStart(BaseModel):
    task_id: str | None = None
    planned_min: int = Field(default=25, ge=1, le=180)


class FocusStop(BaseModel):
    completed: bool = True
    elapsed_seconds: int | None = Field(default=None, ge=0, le=86400)


class QuestionCreate(BaseModel):
    library_id: str
    text: str | None = None
    image_base64: str | None = None
    max_tokens: int | None = Field(default=None, ge=512, le=32768)
    timeout_seconds: int | None = Field(default=None, ge=15, le=600)


class QuestionImportItem(BaseModel):
    question_text: str = Field(min_length=1, max_length=10000)
    options: list[str] = Field(default_factory=list)
    reference_answer: str = ""
    analysis: str = ""
    knowledge_points: list[str] = Field(default_factory=list)
    difficulty: str = "medium"
    image_base64: str | None = Field(default=None, max_length=18_000_000)


class QuestionBatchImport(BaseModel):
    library_id: str
    items: list[QuestionImportItem] = Field(min_length=1, max_length=2000)


class AttemptCreate(BaseModel):
    answer: str = Field(min_length=0, max_length=8000)
    event_id: str | None = Field(default=None, min_length=1, max_length=80)


class CourseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    teacher: str = ""
    course_code: str = Field(default="", max_length=40)
    teaching_class: str = Field(default="", max_length=40)
    weekday: int = Field(default=1, ge=1, le=7)
    start_time: str = "08:00"
    end_time: str = "09:40"
    location: str = ""
    weeks: str = ""
    week_parity: str = "all"
    assignment: str = ""
    note: str = ""
    color: str = "#2f6f78"
    credits: float | None = None
    sessions: list[dict[str, Any]] = Field(default_factory=list)
    week_numbers: list[int] = Field(default_factory=list)


class ModelProfileCreate(BaseModel):
    name: str = Field(default="", max_length=60)
    provider: str = Field(default="custom", max_length=30)
    model: str = Field(min_length=1, max_length=80)
    base_url: str = Field(min_length=1, max_length=300)
    official_url: str = Field(default="", max_length=300)
    note: str = Field(default="", max_length=300)
    api_key: str = Field(min_length=1, max_length=300)


class ModelProfileUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=60)
    provider: str | None = Field(default=None, max_length=30)
    model: str | None = Field(default=None, max_length=80)
    base_url: str | None = Field(default=None, max_length=300)
    official_url: str | None = Field(default=None, max_length=300)
    note: str | None = Field(default=None, max_length=300)


class ModelDiscoveryRequest(BaseModel):
    base_url: str = Field(min_length=1, max_length=300)
    api_key: str = Field(min_length=1, max_length=300)


class CourseImport(BaseModel):
    text: str = Field(min_length=1, max_length=8000)


class CoursePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    teacher: str | None = None
    course_code: str | None = None
    teaching_class: str | None = None
    weekday: int | None = Field(default=None, ge=1, le=7)
    start_time: str | None = None
    end_time: str | None = None
    location: str | None = None
    weeks: str | None = None
    week_parity: Literal["all", "odd", "even"] | None = None
    assignment: str | None = None
    note: str | None = None
    color: str | None = None
    credits: float | None = None
    sessions: list[dict[str, Any]] | None = None
    week_numbers: list[int] | None = None


class CourseExtract(BaseModel):
    text: str = Field(default="", max_length=12000)
    image_base64: str = ""
    use_model: bool = True


class AcademicEventDraft(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    start_date: str
    end_date: str
    start_time: str = ""
    end_time: str = ""
    kind: Literal[
        "semester_start", "semester_end", "holiday", "exam", "makeup", "event"
    ] = "event"
    note: str = ""
    source: str = "manual"


class AcademicEventBatch(BaseModel):
    items: list[AcademicEventDraft] = Field(min_length=1, max_length=200)


class AcademicCalendarExtract(BaseModel):
    text: str = Field(default="", max_length=12000)
    image_base64: str = ""
    use_model: bool = True


class AcademicEventPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    start_date: str | None = None
    end_date: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    kind: Literal[
        "semester_start", "semester_end", "holiday", "exam", "makeup", "event"
    ] | None = None
    note: str | None = None


class MaterialCreate(BaseModel):
    title: str = Field(default="课程资料", max_length=120)
    content: str = Field(min_length=1, max_length=20000)


class MaterialUpload(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    content_base64: str = Field(min_length=1)


class ExamCreate(BaseModel):
    course_name: str = Field(min_length=1, max_length=60)
    exam_date: str
    start_time: str = ""
    end_time: str = ""
    location: str = ""
    seat_number: str = ""
    note: str = ""


class ExamPatch(BaseModel):
    course_name: str | None = Field(default=None, min_length=1, max_length=60)
    exam_date: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    location: str | None = None
    seat_number: str | None = None
    note: str | None = None


class ExamExtract(BaseModel):
    text: str = Field(default="", max_length=12000)
    image_base64: str = ""
    use_model: bool = True


def _validate_exam_times(start_time: str, end_time: str) -> None:
    for value, field_name in (
        (start_time, "开始时间"),
        (end_time, "结束时间"),
    ):
        if value and not re.fullmatch(r"\d{2}:\d{2}", value):
            raise HTTPException(
                400,
                detail={
                    "code": "invalid_exam_time",
                    "message": f"考试{field_name}必须是 HH:MM",
                },
            )
    if start_time and end_time and end_time <= start_time:
        raise HTTPException(
            400,
            detail={
                "code": "invalid_exam_time_range",
                "message": "考试结束时间必须晚于开始时间",
            },
        )


class VisionSettings(BaseModel):
    api_key: str = ""
    base_url: str | None = None
    model: str | None = None


class AiConversationCreate(BaseModel):
    title: str = Field(default="新对话", max_length=80)


class AiConversationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=80)
    archived: bool | None = None


class AiLocalResult(BaseModel):
    user_message: str = Field(min_length=1, max_length=12000)
    assistant_message: str = Field(min_length=1, max_length=12000)


class AiChatRequest(BaseModel):
    conversation_id: str = ""
    message: str = Field(min_length=1, max_length=12000)
    context: str = Field(default="", max_length=30000)
    model_profile_id: str = Field(default="", max_length=80)


class ExperimentUpload(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    content_base64: str = Field(min_length=1)
    use_model: bool = True


class ExperimentText(BaseModel):
    csv_text: str = Field(min_length=1, max_length=200000)


class ExperimentProcessRequest(BaseModel):
    csv_text: str = Field(min_length=1, max_length=200000)
    filename: str = Field(default="实验数据处理.csv", max_length=200)
    protocol: dict[str, Any]


class ExperimentUncertainty(BaseModel):
    values: list[float] = Field(min_length=1, max_length=10000)
    instrument_error: float = Field(default=0.0, ge=0)
    distribution: Literal["rectangular", "normal"] = "rectangular"
    coverage_factor: float = Field(default=2.0, gt=0, le=10)


class ExperimentFit(BaseModel):
    xs: list[float] = Field(min_length=2, max_length=10000)
    ys: list[float] = Field(min_length=2, max_length=10000)


class ExperimentReportRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    template_text: str = Field(default="", max_length=20000)
    requirements: str = Field(default="", max_length=12000)
    analysis: dict[str, Any] = Field(default_factory=dict)
    use_model: bool = True


class ExperimentReportExport(BaseModel):
    title: str = Field(default="实验报告", max_length=120)
    markdown: str = Field(min_length=1, max_length=200000)
    format: Literal["md", "docx", "pdf"] = "docx"


@router.get("/overview", summary="学习空间概览")
def overview(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    active = container.learning_store.active_focus(owner)
    tasks = container.learning_store.list_tasks(owner)
    libraries = container.learning_store.list_libraries(owner)
    hour = __import__("datetime").datetime.now().hour
    greeting = "早上好，今天先做一件最重要的事。" if 4 <= hour < 11 else "今天想先推进哪一项？"
    if hour >= 23 or hour < 4:
        greeting = "已经很晚了，完成这一小段就去休息吧。"
    return {
        "greeting": greeting,
        "vision_mode": container.learning.vision_mode(owner),
        "vision_configured": container.learning.active_profile(owner) is not None,
        "vision_ready": container.learning.credentials(owner) is not None,
        "vision_model": container.learning.vision_model(owner),
        "today_focus_min": container.learning_store.focus_today_minutes(owner),
        "pending_tasks": sum(1 for task in tasks if task["status"] == "pending"),
        "libraries": len(libraries),
        "active_focus": active,
        "tasks": [container.learning.public_task(task) for task in tasks],
        "recent_focus": container.learning_store.recent_focus(owner, 6),
    }


@router.get("/tasks", summary="任务清单")
def list_tasks(
    on_date: str | None = None,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    tasks = container.learning_store.list_tasks(owner, on_date)
    return {"items": [container.learning.public_task(task) for task in tasks]}


@router.post("/tasks/parse", summary="自然语言解析任务")
def parse_tasks(payload: PlanRequest, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    if payload.use_model:
        try:
            tasks = container.learning.parse_plan_with_model(owner, payload.text)
            return {"items": tasks, "mode": "model"}
        except ValueError as exc:
            raise HTTPException(
                400,
                detail={"code": "plan_model_failed", "message": str(exc)},
            ) from exc
    tasks = container.learning.parse_plan(payload.text)
    return {"items": tasks, "mode": "rule"}


@router.post("/tasks", summary="导入任务清单")
def create_tasks(payload: TaskBatch, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    tasks = container.learning_store.create_tasks(
        owner, [task.model_dump() for task in payload.tasks]
    )
    items = [container.learning.public_task(task) for task in tasks]
    for task in items:
        _sync_entity(owner, "task", task)
    container.growth.invalidate_dashboard(owner)
    return {"items": items}


@router.patch("/tasks/{task_id}", summary="更新任务")
def update_task(
    task_id: str,
    payload: TaskPatch,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    task = container.learning_store.update_task(
        task_id, owner, payload.model_dump(exclude_none=True)
    )
    if task is None:
        raise HTTPException(404, detail={"code": "task_not_found", "message": "任务不存在"})
    item = container.learning.public_task(task)
    _sync_entity(owner, "task", item)
    container.growth.invalidate_dashboard(owner)
    return item


@router.delete("/tasks/{task_id}", summary="删除任务")
def delete_task(task_id: str, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    if not container.learning_store.delete_task(task_id, owner):
        raise HTTPException(404, detail={"code": "task_not_found", "message": "任务不存在"})
    _sync_entity(
        owner,
        "task",
        {"id": task_id},
        deleted_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    container.growth.invalidate_dashboard(owner)
    return {"deleted": True}


@router.get("/focus/active", summary="当前专注")
def active_focus(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    return {"item": get_container().learning_store.active_focus(owner)}


@router.post("/focus/start", summary="开始专注")
def start_focus(payload: FocusStart, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    current = container.learning_store.active_focus(owner)
    if current:
        return {"item": current, "reused": True}
    if payload.task_id and container.learning_store.get_task(payload.task_id, owner) is None:
        raise HTTPException(404, detail={"code": "task_not_found", "message": "任务不存在"})
    item = container.learning_store.start_focus(owner, payload.task_id, payload.planned_min)
    return {"item": item, "reused": False}


@router.post("/focus/{focus_id}/stop", summary="结束专注")
def stop_focus(
    focus_id: str,
    payload: FocusStop,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    item = container.learning_store.stop_focus(
        focus_id,
        owner,
        payload.completed,
        elapsed_seconds=payload.elapsed_seconds,
    )
    if item is None:
        raise HTTPException(404, detail={"code": "focus_not_found", "message": "专注记录不存在"})
    container.growth.invalidate_dashboard(owner)
    encouragement = container.learning.encouragement(
        int(item.get("actual_min") or 0), int(item.get("planned_min") or 0)
    )
    return {"item": item, "encouragement": encouragement}


@router.get("/focus/stats", summary="专注统计")
def focus_stats(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    return {
        "today_min": container.learning_store.focus_today_minutes(owner),
        "recent": container.learning_store.recent_focus(owner, 10),
    }


@router.get("/focus/{focus_id}", summary="专注记录详情")
def focus_detail(
    focus_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    item = get_container().learning_store.get_focus(focus_id, owner)
    if item is None:
        raise HTTPException(
            404,
            detail={"code": "focus_not_found", "message": "专注记录不存在"},
        )
    return {"item": item}


@router.get("/libraries", summary="错题本列表")
def list_libraries(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    return {"items": get_container().learning_store.list_libraries(owner)}


@router.post("/libraries", summary="新建错题本")
def create_library(payload: LibraryCreate, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    return get_container().learning_store.create_library(owner, payload.name, payload.subject)


@router.get("/libraries/trash", summary="错题本回收站")
def list_library_trash(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    return {
        "items": get_container().learning_store.list_trash_libraries(owner),
        "retention_days": 7,
    }


@router.delete("/libraries/{library_id}", summary="删除错题本（移入回收站）")
def delete_library(library_id: str, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    library = get_container().learning_store.soft_delete_library(library_id, owner)
    if library is None:
        raise HTTPException(404, detail={"code": "library_not_found", "message": "错题本不存在"})
    return {"deleted": True, "purge_at": library.get("purge_at")}


@router.post("/libraries/{library_id}/restore", summary="恢复错题本")
def restore_library(library_id: str, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    library = get_container().learning_store.restore_library(library_id, owner)
    if library is None:
        raise HTTPException(404, detail={"code": "library_not_found", "message": "回收站中没有这个错题本"})
    return {"restored": True, "item": library}


@router.delete("/libraries/{library_id}/permanent", summary="彻底删除错题本")
def purge_library(library_id: str, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    if not get_container().learning_store.purge_library(library_id, owner):
        raise HTTPException(404, detail={"code": "library_not_found", "message": "回收站中没有这个错题本"})
    return {"purged": True}


@router.get("/questions", summary="错题列表")
def list_questions(
    library_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    if container.learning_store.get_library(library_id, owner) is None:
        raise HTTPException(404, detail={"code": "library_not_found", "message": "错题本不存在"})
    return {
        "items": [
            container.learning.public_question(question)
            for question in container.learning_store.list_questions(owner, library_id)
        ]
    }


@router.post("/questions", summary="上传错题")
def create_question(
    payload: QuestionCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    if not payload.text and not payload.image_base64:
        raise HTTPException(400, detail={"code": "empty_question", "message": "请上传图片或输入题目"})
    try:
        return get_container().learning.create_question(
            owner,
            library_id=payload.library_id,
            text=payload.text,
            image_base64=payload.image_base64,
            max_tokens=payload.max_tokens,
            timeout_seconds=payload.timeout_seconds,
        )
    except LookupError as exc:
        raise HTTPException(404, detail={"code": "library_not_found", "message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "invalid_image", "message": str(exc)}) from exc


@router.post("/questions/batch", summary="将单题或多题导入指定错题库")
def create_question_batch(
    payload: QuestionBatchImport,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    if container.learning_store.get_library(payload.library_id, owner) is None:
        raise HTTPException(404, detail={"code": "library_not_found", "message": "错题库不存在"})
    existing = {
        question["question_text"].strip()
        for question in container.learning_store.list_questions(owner, payload.library_id)
    }
    created = []
    skipped = 0
    for item in payload.items:
        text = item.question_text.strip()
        if text in existing:
            skipped += 1
            continue
        image_path = None
        if item.image_base64:
            try:
                image_path, _ = container.learning.preprocess_image(
                    item.image_base64,
                    owner,
                )
            except ValueError as exc:
                raise HTTPException(
                    400,
                    detail={
                        "code": "invalid_image",
                        "message": f"第 {len(created) + skipped + 1} 道题的图片无法保存：{exc}",
                    },
                ) from exc
        created.append(
            container.learning_store.create_question(
                library_id=payload.library_id,
                owner_id=owner,
                question_text=item.question_text,
                image_path=str(image_path) if image_path else None,
                options=item.options,
                reference_answer=item.reference_answer,
                analysis=item.analysis,
                knowledge_points="、".join(item.knowledge_points),
                difficulty=item.difficulty,
            )
        )
        existing.add(text)
    return {
        "count": len(created),
        "skipped": skipped,
        "items": [container.learning.public_question(item, include_answer=True) for item in created],
    }


@router.get("/questions/trash", summary="错题回收站")
def list_question_trash(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    return {
        "items": [
            container.learning.public_question(question)
            for question in container.learning_store.list_trash_questions(owner)
        ],
        "retention_days": 7,
    }


@router.delete("/questions/{question_id}", summary="删除错题（移入回收站）")
def delete_question(question_id: str, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    question = get_container().learning_store.soft_delete_question(question_id, owner)
    if question is None:
        raise HTTPException(404, detail={"code": "question_not_found", "message": "题目不存在"})
    return {"deleted": True, "purge_at": question.get("purge_at")}


@router.post("/questions/{question_id}/restore", summary="从回收站恢复错题")
def restore_question(question_id: str, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    question = container.learning_store.restore_question(question_id, owner)
    if question is None:
        raise HTTPException(404, detail={"code": "question_not_found", "message": "回收站中没有这道题"})
    return {"restored": True, "item": container.learning.public_question(question)}


@router.delete("/questions/{question_id}/permanent", summary="彻底删除错题")
def purge_question(question_id: str, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    if not get_container().learning_store.purge_question(question_id, owner):
        raise HTTPException(404, detail={"code": "question_not_found", "message": "回收站中没有这道题"})
    return {"purged": True}


@router.get("/questions/{question_id}/solution", summary="查看参考答案与解析")
def question_solution(
    question_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    question = container.learning_store.get_question(question_id, owner)
    if question is None:
        raise HTTPException(404, detail={"code": "question_not_found", "message": "题目不存在"})
    return container.learning.public_question(question, include_answer=True)


@router.get("/questions/{question_id}", summary="练习题目（不含答案）")
def get_question(question_id: str, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    question = container.learning_store.get_question(question_id, owner)
    if question is None:
        raise HTTPException(404, detail={"code": "question_not_found", "message": "题目不存在"})
    return container.learning.public_question(question)


@router.post("/questions/{question_id}/attempts", summary="提交作答")
def submit_attempt(
    question_id: str,
    payload: AttemptCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    question = container.learning_store.get_question(question_id, owner)
    if question is None:
        raise HTTPException(404, detail={"code": "question_not_found", "message": "题目不存在"})
    if payload.event_id:
        existing = container.learning_store.get_attempt_by_client_event(
            owner,
            payload.event_id,
        )
        if existing is not None:
            feedback = existing.get("feedback_json") or "{}"
            try:
                parsed_feedback = json.loads(feedback)
            except (TypeError, ValueError):
                parsed_feedback = {}
            return {
                "attempt": existing,
                "feedback": parsed_feedback,
                "review": {
                    "due": question.get("review_due") or "",
                    "streak": int(question.get("review_streak") or 0),
                    "duplicate": True,
                },
                "duplicate": True,
            }
    try:
        feedback = container.learning.grade(question, payload.answer, owner)
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "grading_failed", "message": str(exc)}) from exc
    attempt = container.learning_store.create_attempt(
        question_id=question_id,
        owner_id=owner,
        answer_text=payload.answer,
        correctness=feedback["correctness"],
        score=float(feedback["score"]),
        feedback=feedback,
        client_event_id=payload.event_id,
    )
    review = container.learning.schedule_review(owner, question, feedback["correctness"])
    return {"attempt": attempt, "feedback": feedback, "review": review}


class AssignmentExtractRequest(BaseModel):
    text: str | None = None
    image_base64: str | None = None


class TeachbackRequest(BaseModel):
    explanation: str = Field(min_length=1, max_length=8000)


@router.post("/questions/{question_id}/teachback", summary="错题复述检查")
def teachback(
    question_id: str,
    payload: TeachbackRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    question = container.learning_store.get_question(question_id, owner)
    if question is None:
        raise HTTPException(404, detail={"code": "question_not_found", "message": "题目不存在"})
    try:
        return container.learning.teachback(question, payload.explanation, owner)
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "teachback_failed", "message": str(exc)}) from exc


@router.post("/assignments/extract", summary="从文字/图片提取作业")
def extract_assignments(
    payload: AssignmentExtractRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    try:
        items = get_container().learning.extract_assignments(
            owner,
            text=payload.text,
            image_base64=payload.image_base64,
        )
        return {"items": items}
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "assignment_extract_failed", "message": str(exc)}) from exc


@router.get("/review", summary="今日错题复习")
def review_queue(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    return get_container().learning.review_due(owner)


@router.get("/attempts", summary="最近作答记录")
def recent_attempts(
    limit: int = Query(default=50, ge=1, le=200),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    return {
        "items": get_container().learning_store.list_recent_attempts(owner, limit)
    }


@router.get("/report", summary="学习报告")
def learning_report(
    days: int = Query(default=7, ge=1, le=30),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    return get_container().learning.learning_report(owner, days)


@router.get("/courses/{course_id}/materials", summary="课程资料列表")
def course_materials(
    course_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    try:
        return {"items": get_container().learning.list_materials(owner, course_id)}
    except LookupError as exc:
        raise HTTPException(404, detail={"code": "course_not_found", "message": str(exc)}) from exc


@router.post("/courses/{course_id}/materials", summary="新增课程资料")
def add_course_material(
    course_id: str,
    payload: MaterialCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    try:
        return get_container().learning.add_material(
            owner, course_id, title=payload.title, content=payload.content
        )
    except LookupError as exc:
        raise HTTPException(404, detail={"code": "course_not_found", "message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "material_invalid", "message": str(exc)}) from exc


@router.post("/courses/{course_id}/materials/upload", summary="上传课程资料文件")
def upload_course_material(
    course_id: str,
    payload: MaterialUpload,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    try:
        import base64

        data = base64.b64decode(payload.content_base64, validate=True)
        return get_container().learning.add_material_file(
            owner, course_id, filename=payload.filename, data=data
        )
    except (ValueError, LookupError) as exc:
        raise HTTPException(400, detail={"code": "material_upload_failed", "message": str(exc)}) from exc


@router.get("/courses/{course_id}/materials/search", summary="课程资料检索")
def search_course_materials(
    course_id: str,
    q: str = Query(default="", max_length=300),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    return {"items": get_container().learning.search_materials(owner, course_id, q)}


@router.get("/exam-room", summary="考试周作战室")
def exam_room(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    return get_container().learning.exam_room(owner)


@router.post("/exams", summary="新增考试")
def create_exam(payload: ExamCreate, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    _validate_exam_times(payload.start_time, payload.end_time)
    try:
        return get_container().learning.create_exam(owner, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "invalid_exam", "message": str(exc)}) from exc


@router.post("/exams/extract", summary="从截图或文字提取考试安排")
def extract_exams(
    payload: ExamExtract,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    try:
        return get_container().learning.extract_exams(
            owner,
            text=payload.text,
            image_base64=payload.image_base64,
            use_model=payload.use_model,
        )
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "exam_extract_failed", "message": str(exc)},
        ) from exc


@router.patch("/exams/{exam_id}", summary="编辑考试")
def update_exam(
    exam_id: str,
    payload: ExamPatch,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    if payload.exam_date:
        try:
            date.fromisoformat(payload.exam_date)
        except ValueError as exc:
            raise HTTPException(
                400,
                detail={"code": "invalid_exam_date", "message": "考试日期必须是 YYYY-MM-DD"},
            ) from exc
    _validate_exam_times(payload.start_time or "", payload.end_time or "")
    exam = get_container().learning_store.update_exam(
        exam_id,
        owner,
        payload.model_dump(exclude_none=True),
    )
    if exam is None:
        raise HTTPException(404, detail={"code": "exam_not_found", "message": "考试不存在"})
    return get_container().learning.public_exam(exam)


@router.delete("/exams/{exam_id}", summary="删除考试")
def delete_exam(exam_id: str, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    if not get_container().learning_store.delete_exam(exam_id, owner):
        raise HTTPException(404, detail={"code": "exam_not_found", "message": "考试不存在"})
    return {"deleted": True}


@router.post("/exams/{exam_id}/plan", summary="生成/重排考试复习计划")
def plan_exam(exam_id: str, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    try:
        return get_container().learning.generate_exam_plan(owner, exam_id)
    except LookupError as exc:
        raise HTTPException(404, detail={"code": "exam_not_found", "message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "exam_plan_invalid", "message": str(exc)}) from exc


class SemesterStart(BaseModel):
    start_date: str = ""


class CalendarSettingsPatch(BaseModel):
    semester_start: str = ""
    semester_end: str = ""
    period_times: list[dict[str, Any]] = Field(default_factory=list)


class ActivityPing(BaseModel):
    seconds: int = Field(default=60, ge=1, le=600)


class ReadingPagePing(BaseModel):
    document_id: str = Field(min_length=1, max_length=100)
    page: int = Field(default=1, ge=1)
    char_count: int = Field(default=0, ge=0, le=200000)


class SiteViewPing(BaseModel):
    view: str = Field(min_length=1, max_length=60)
    label: str = Field(min_length=1, max_length=80)


@router.get("/calendar/settings", summary="日历设置")
def calendar_settings(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    return get_container().learning_store.calendar_settings(owner)


@router.put("/calendar/settings", summary="保存学期开始日期")
def save_calendar_settings(
    payload: CalendarSettingsPatch,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    start = payload.semester_start.strip()
    end = payload.semester_end.strip()
    for value in (start, end):
        if not value:
            continue
        try:
            date.fromisoformat(value)
        except ValueError as exc:
            raise HTTPException(
                400, detail={"code": "invalid_semester_date", "message": "学期日期必须是 YYYY-MM-DD"}
            ) from exc
    if start and end and end < start:
        raise HTTPException(
            400,
            detail={"code": "invalid_semester_range", "message": "结束日期不能早于开始日期"},
        )
    return get_container().learning_store.save_calendar_settings(
        owner,
        semester_start=start,
        semester_end=end,
        period_times=payload.period_times,
    )


@router.get("/calendar/week", summary="学习周视图")
def calendar_week(
    start: str | None = None,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    try:
        start_date = date.fromisoformat(start) if start else date.today()
    except ValueError as exc:
        raise HTTPException(
            400, detail={"code": "invalid_week_start", "message": "start 必须是 YYYY-MM-DD"}
        ) from exc
    return get_container().learning.calendar_week(owner, start_date)


@router.get("/calendar", summary="学习日历")
def calendar_view(
    year: int | None = None,
    month: int | None = None,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    today = date.today()
    return get_container().learning.calendar_month(owner, year or today.year, month or today.month)


@router.post("/activity/ping", summary="记录当前学习时长")
def activity_ping(
    payload: ActivityPing,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    get_container().learning_store.record_activity(owner, payload.seconds)
    return {"recorded": payload.seconds}


@router.get("/achievements", summary="学习成就与使用记录")
def achievements(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    summary = container.learning_store.activity_summary(owner)
    dates = {row["activity_date"] for row in summary["activity"]}
    streak = 0
    cursor = date.today()
    while cursor.isoformat() in dates:
        streak += 1
        cursor -= __import__("datetime").timedelta(days=1)
    metrics = {
        "usage_minutes": round(summary["total_seconds"] / 60),
        "reading_documents": summary["reading_documents"],
        "reading_chars": summary["reading_chars"],
        "reading_pages": summary["reading_pages"],
        "focus_minutes": summary["focus_minutes"],
        "tasks_completed": summary["tasks_completed"],
        "questions_total": summary["questions_total"],
        "attempts_total": summary["attempts_total"],
        "attempts_correct": summary["attempts_correct"],
        "active_days": len(dates),
        "streak_days": streak,
    }
    achievements = [
        {"key": "reader", "name": "资料猎手", "value": summary["reading_documents"], "target": 10, "unit": "份资料"},
        {"key": "words", "name": "文字矿工", "value": summary["reading_chars"], "target": 100000, "unit": "字"},
        {"key": "focus", "name": "深度专注", "value": summary["focus_minutes"], "target": 1200, "unit": "分钟"},
        {"key": "tasks", "name": "任务清道夫", "value": summary["tasks_completed"], "target": 100, "unit": "项"},
        {"key": "mistakes", "name": "错题修复师", "value": summary["attempts_total"], "target": 200, "unit": "次作答"},
        {"key": "streak", "name": "连续学习", "value": streak, "target": 30, "unit": "天"},
    ]
    for item in achievements:
        ratio = min(1, item["value"] / item["target"]) if item["target"] else 0
        item["level"] = min(5, int(ratio * 5) + (1 if item["value"] else 0))
        item["progress"] = round(ratio * 100)
    return {"metrics": metrics, "achievements": achievements}


@router.post("/activity/reading", summary="记录实际阅读过的资料页")
def reading_page_ping(
    payload: ReadingPagePing,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    get_container().learning_store.record_reading_page(
        owner,
        payload.document_id,
        payload.page,
        payload.char_count,
    )
    return {"recorded": True, "page": payload.page, "char_count": payload.char_count}


@router.post("/activity/site-view", summary="记录网站页面使用历史")
def record_site_view(
    payload: SiteViewPing,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    return {
        "item": get_container().learning_store.record_site_history(
            owner,
            payload.view,
            payload.label,
        )
    }


@router.get("/activity/site-history", summary="网站页面使用历史")
def site_history(
    limit: int = Query(default=20, ge=1, le=100),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    return {"items": get_container().learning_store.list_site_history(owner, limit)}


@router.get("/courses", summary="课程表")
def list_courses(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    return {
        "items": [
            container.learning.public_course(course)
            for course in container.learning_store.list_courses(owner)
        ]
    }


@router.post("/courses", summary="新增课程")
def create_course(payload: CourseCreate, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    try:
        course = get_container().learning.save_course(owner, payload.model_dump())
    except CourseConflictError as exc:
        raise HTTPException(
            409,
            detail={"code": "course_time_conflict", "message": str(exc), "conflict": exc.conflict},
        ) from exc
    _sync_entity(owner, "course", course)
    return course


@router.delete("/courses/{course_id}", summary="删除课程")
def delete_course(
    course_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    if not container.learning_store.delete_course(course_id, owner):
        raise HTTPException(404, detail={"code": "course_not_found", "message": "课程不存在"})
    _sync_entity(
        owner,
        "course",
        {"id": course_id},
        deleted_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    return {"deleted": True}


@router.patch("/courses/{course_id}", summary="编辑课程")
def update_course(
    course_id: str,
    payload: CoursePatch,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    try:
        course = get_container().learning.save_course(
            owner,
            payload.model_dump(exclude_none=True),
            course_id=course_id,
        )
    except CourseConflictError as exc:
        raise HTTPException(
            409,
            detail={"code": "course_time_conflict", "message": str(exc), "conflict": exc.conflict},
        ) from exc
    if course is None:
        raise HTTPException(404, detail={"code": "course_not_found", "message": "课程不存在"})
    _sync_entity(owner, "course", course)
    return course


@router.post("/courses/import", summary="粘贴导入课程表")
def import_courses(payload: CourseImport, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    try:
        items = container.learning.import_courses(owner, payload.text)
    except CourseConflictError as exc:
        raise HTTPException(
            409,
            detail={"code": "course_time_conflict", "message": str(exc), "conflict": exc.conflict},
        ) from exc
    if not items:
        raise HTTPException(
            400,
            detail={"code": "no_courses_parsed", "message": "没有解析出课程，请用“周一 08:00-09:40 课程名 地点”格式"},
        )
    return {"items": items, "count": len(items)}


@router.post("/courses/extract", summary="从截图或口述课表提取课程草稿")
def extract_courses(
    payload: CourseExtract,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    try:
        return get_container().learning.extract_courses(
            owner,
            text=payload.text,
            image_base64=payload.image_base64,
            use_model=payload.use_model,
        )
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "course_extract_failed", "message": str(exc)},
        ) from exc


@router.get("/academic-calendar", summary="校历事项")
def list_academic_events(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    return {"items": get_container().learning_store.list_academic_events(owner)}


@router.post("/academic-calendar/extract", summary="从截图或文字提取校历")
def extract_academic_calendar(
    payload: AcademicCalendarExtract,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    try:
        return get_container().learning.extract_academic_calendar(
            owner,
            text=payload.text,
            image_base64=payload.image_base64,
            use_model=payload.use_model,
        )
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "academic_calendar_extract_failed", "message": str(exc)},
        ) from exc


@router.post("/academic-calendar", summary="导入校历事项")
def create_academic_events(
    payload: AcademicEventBatch,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    try:
        items = get_container().learning_store.create_academic_events(
            owner, [item.model_dump() for item in payload.items]
        )
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "invalid_academic_event", "message": str(exc)}) from exc
    return {"items": items, "count": len(items)}


@router.patch("/academic-calendar/{event_id}", summary="编辑校历事项")
def update_academic_event(
    event_id: str,
    payload: AcademicEventPatch,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    item = get_container().learning_store.update_academic_event(
        event_id, owner, payload.model_dump(exclude_none=True)
    )
    if item is None:
        raise HTTPException(404, detail={"code": "academic_event_not_found", "message": "校历事项不存在"})
    return item


@router.delete("/academic-calendar/{event_id}", summary="删除校历事项")
def delete_academic_event(
    event_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    if not get_container().learning_store.delete_academic_event(event_id, owner):
        raise HTTPException(404, detail={"code": "academic_event_not_found", "message": "校历事项不存在"})
    return {"deleted": True}


@router.get("/model-profiles", summary="我的模型配置列表")
def list_model_profiles(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    return {"items": get_container().learning.list_profiles(owner)}


@router.post("/model-profiles", summary="新增模型配置")
def create_model_profile(
    payload: ModelProfileCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    try:
        return get_container().learning.create_profile(
            owner,
            name=payload.name,
            provider=payload.provider,
            model=payload.model,
            base_url=payload.base_url,
            official_url=payload.official_url,
            note=payload.note,
            api_key=payload.api_key,
        )
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "profile_invalid", "message": str(exc)}) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, detail={"code": "profile_encrypt_failed", "message": str(exc)}) from exc


@router.post("/model-profiles/discover", summary="发现供应商可用模型")
def discover_model_profile_options(
    payload: ModelDiscoveryRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    del user
    try:
        return get_container().learning.discover_models(
            base_url=payload.base_url,
            api_key=payload.api_key,
        )
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "model_discovery_failed", "message": str(exc)},
        ) from exc


@router.patch("/model-profiles/{profile_id}", summary="修改模型配置元数据")
def update_model_profile(
    profile_id: str,
    payload: ModelProfileUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    try:
        return get_container().learning.update_profile(
            owner, profile_id, payload.model_dump(exclude_none=True)
        )
    except LookupError as exc:
        raise HTTPException(404, detail={"code": "profile_not_found", "message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "profile_invalid", "message": str(exc)}) from exc


@router.delete("/model-profiles/{profile_id}", summary="删除模型配置")
def delete_model_profile(
    profile_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    try:
        return get_container().learning.delete_profile(owner, profile_id)
    except LookupError as exc:
        raise HTTPException(404, detail={"code": "profile_not_found", "message": str(exc)}) from exc


@router.get("/ai/conversations", summary="AI 对话历史")
def list_ai_conversations(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    return {"items": get_container().learning_store.list_ai_conversations(owner)}


@router.post("/ai/conversations", summary="新建 AI 对话")
def create_ai_conversation(
    payload: AiConversationCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    return get_container().learning_store.create_ai_conversation(owner, payload.title)


@router.patch("/ai/conversations/{conversation_id}", summary="重命名 AI 对话")
def rename_ai_conversation(
    conversation_id: str,
    payload: AiConversationUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    store = get_container().learning_store
    if payload.title is not None:
        if not store.update_ai_conversation_title(conversation_id, owner, payload.title):
            raise HTTPException(
                404,
                detail={"code": "conversation_not_found", "message": "对话不存在"},
            )
    if payload.archived is not None:
        if not store.set_ai_conversation_archived(
            conversation_id,
            owner,
            payload.archived,
        ):
            raise HTTPException(
                404,
                detail={"code": "conversation_not_found", "message": "对话不存在"},
            )
    conversation = store.get_ai_conversation(conversation_id, owner)
    if conversation is None:
        raise HTTPException(
            404,
            detail={"code": "conversation_not_found", "message": "对话不存在"},
        )
    return conversation


@router.get("/ai/conversations/{conversation_id}", summary="读取 AI 对话")
def get_ai_conversation(
    conversation_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    conversation = get_container().learning_store.get_ai_conversation(
        conversation_id,
        owner,
    )
    if conversation is None:
        raise HTTPException(
            404,
            detail={"code": "conversation_not_found", "message": "对话不存在"},
        )
    return conversation


@router.post("/ai/conversations/{conversation_id}/local-result", summary="保存本机工具结果")
def append_ai_local_result(
    conversation_id: str,
    payload: AiLocalResult,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    store = get_container().learning_store
    if store.get_ai_conversation(conversation_id, owner) is None:
        raise HTTPException(
            404,
            detail={"code": "conversation_not_found", "message": "对话不存在"},
        )
    store.append_ai_message(conversation_id, owner, "user", payload.user_message)
    store.append_ai_message(conversation_id, owner, "assistant", payload.assistant_message)
    conversation = store.get_ai_conversation(conversation_id, owner)
    if conversation is None:
        raise HTTPException(
            404,
            detail={"code": "conversation_not_found", "message": "对话不存在"},
        )
    return conversation


@router.delete("/ai/conversations/{conversation_id}", summary="删除 AI 对话")
def delete_ai_conversation(
    conversation_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    if not get_container().learning_store.delete_ai_conversation(conversation_id, owner):
        raise HTTPException(
            404,
            detail={"code": "conversation_not_found", "message": "对话不存在"},
        )
    return {"deleted": True}


@router.post("/ai/chat", summary="与学习助手对话")
def ai_chat(
    payload: AiChatRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    try:
        return get_container().learning.chat(
            owner,
            message=payload.message,
            conversation_id=payload.conversation_id,
            context=payload.context,
            model_profile_id=payload.model_profile_id,
        )
    except LookupError as exc:
        raise HTTPException(
            404,
            detail={"code": "conversation_not_found", "message": str(exc)},
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "ai_chat_failed", "message": str(exc)},
        ) from exc


@router.post("/experiments/analyze", summary="导入并分析实验数据或要求文件")
def analyze_experiment(
    payload: ExperimentUpload,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    try:
        raw = base64.b64decode(payload.content_base64, validate=True)
        return get_container().learning.analyze_experiment_upload(
            owner,
            filename=payload.filename,
            data=raw,
            use_model=payload.use_model,
        )
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "experiment_import_failed", "message": str(exc)},
        ) from exc


@router.post("/experiments/analyze-text", summary="分析粘贴的实验表格")
def analyze_experiment_text(
    payload: ExperimentText,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _owner(user)
    try:
        return {
            "kind": "table",
            "dataset": get_container().learning.analyze_experiment_table(payload.csv_text),
            "extracted_text": payload.csv_text,
        }
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "experiment_table_invalid", "message": str(exc)},
        ) from exc


@router.post("/experiments/process", summary="按已确认口径处理实验数据")
def process_experiment_data(
    payload: ExperimentProcessRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _owner(user)
    try:
        return get_container().learning.process_experiment_table(
            payload.csv_text,
            protocol=payload.protocol,
            filename=payload.filename,
        )
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "experiment_process_invalid", "message": str(exc)},
        ) from exc


@router.post("/experiments/uncertainty", summary="计算 A/B 类与合成不确定度")
def experiment_uncertainty(
    payload: ExperimentUncertainty,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _owner(user)
    try:
        return get_container().learning.experiment_uncertainty(
            payload.values,
            instrument_error=payload.instrument_error,
            distribution=payload.distribution,
            coverage_factor=payload.coverage_factor,
        )
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "uncertainty_failed", "message": str(exc)},
        ) from exc


@router.post("/experiments/fit", summary="线性拟合")
def experiment_fit(
    payload: ExperimentFit,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _owner(user)
    try:
        return get_container().learning.experiment_linear_fit(payload.xs, payload.ys)
    except ValueError as exc:
        raise HTTPException(
            400,
            detail={"code": "fit_failed", "message": str(exc)},
        ) from exc


@router.post("/experiments/report", summary="生成实验报告草稿")
def experiment_report(
    payload: ExperimentReportRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    return get_container().learning.experiment_report(
        owner,
        title=payload.title,
        template_text=payload.template_text,
        requirements=payload.requirements,
        analysis=payload.analysis,
        use_model=payload.use_model,
    )


@router.post("/experiments/report/export", summary="导出实验报告")
def export_experiment_report(
    payload: ExperimentReportExport,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _owner(user)
    try:
        data, media_type, filename = get_container().learning.export_experiment_report(
            markdown=payload.markdown,
            title=payload.title,
            output_format=payload.format,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            400,
            detail={"code": "report_export_failed", "message": str(exc)},
        ) from exc
    return {
        "filename": filename,
        "media_type": media_type,
        "content_base64": base64.b64encode(data).decode("ascii"),
    }


@router.post("/model-profiles/{profile_id}/test", summary="测试模型配置")
def test_model_profile(
    profile_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    try:
        return get_container().learning.test_profile(owner, profile_id)
    except LookupError as exc:
        raise HTTPException(404, detail={"code": "profile_not_found", "message": str(exc)}) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, detail={"code": "profile_test_failed", "message": str(exc)}) from exc


@router.post("/model-profiles/{profile_id}/activate", summary="启用模型配置")
def activate_model_profile(
    profile_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    try:
        return get_container().learning.activate_profile(owner, profile_id)
    except LookupError as exc:
        raise HTTPException(404, detail={"code": "profile_not_found", "message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "profile_not_ready", "message": str(exc)}) from exc


@router.get("/settings/vision", summary="我的当前视觉模型配置")
def vision_settings(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    return get_container().learning.vision_settings_public(owner)


@router.post("/settings/vision", summary="保存我的视觉模型 API Key")
def set_vision_settings(
    payload: VisionSettings,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    container = get_container()
    public = container.learning.vision_settings_public(owner)
    base_url = (payload.base_url or "").strip() or public.get("base_url") or ""
    model = (payload.model or "").strip() or public.get("model") or container.settings.learning_vision_model
    try:
        container.learning.save_vision_settings(
            owner,
            api_key=payload.api_key or "",
            base_url=base_url,
            model=model,
        )
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "invalid_vision_settings", "message": str(exc)}) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            500,
            detail={"code": "encryption_failed", "message": f"API Key 加密保存失败：{exc}"},
        ) from exc
    return container.learning.vision_settings_public(owner)


@router.delete("/settings/vision", summary="删除我的视觉模型 Key")
def delete_vision_settings(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    deleted = get_container().learning.delete_vision_settings(owner)
    if not deleted:
        raise HTTPException(404, detail={"code": "vision_not_configured", "message": "还没有配置 Key"})
    return {"deleted": True}


@router.post("/settings/vision/test", summary="测试我的视觉模型配置")
def test_vision(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    try:
        return get_container().learning.test_vision(owner)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, detail={"code": "vision_test_failed", "message": str(exc)}) from exc
