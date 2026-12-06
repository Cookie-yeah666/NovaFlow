"""Life workspace API."""

from __future__ import annotations

import base64
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.deps import get_container
from app.life.service import LifeError


router = APIRouter(prefix="/life", tags=["生活空间"])


class HabitCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class HabitReminder(BaseModel):
    hour: int = Field(ge=0, le=23)
    minute: int = Field(ge=0, le=59)
    days: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])


class HabitRecordCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    type: Literal["boolean", "numerical"] = "boolean"
    question: str = Field(default="", max_length=300)
    description: str = Field(default="", max_length=3000)
    color: str = Field(default="#2D7560", max_length=20)
    frequency_numerator: int = Field(default=1, ge=1, le=31)
    frequency_denominator: int = Field(default=1, ge=1, le=365)
    target_value: float = Field(default=0, ge=0)
    target_type: Literal["at_least", "at_most"] = "at_least"
    unit: str = Field(default="", max_length=30)
    category: str = Field(default="", max_length=60)
    reminder: HabitReminder | None = None


class HabitRecordUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    type: Literal["boolean", "numerical"] | None = None
    question: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=3000)
    color: str | None = Field(default=None, max_length=20)
    frequency_numerator: int | None = Field(default=None, ge=1, le=31)
    frequency_denominator: int | None = Field(default=None, ge=1, le=365)
    target_value: float | None = Field(default=None, ge=0)
    target_type: Literal["at_least", "at_most"] | None = None
    unit: str | None = Field(default=None, max_length=30)
    category: str | None = Field(default=None, max_length=60)
    reminder: HabitReminder | None = None


class HabitArchiveRequest(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=500)
    archived: bool


class HabitIdsRequest(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=500)


class HabitEntryUpdate(BaseModel):
    state: Literal["unknown", "no", "auto", "yes", "skip"]
    numeric_value: float | None = Field(default=None, ge=0)
    notes: str = Field(default="", max_length=3000)


class HabitPreferencesUpdate(BaseModel):
    single_click: bool | None = None
    skip_enabled: bool | None = None
    unknown_enabled: bool | None = None
    midnight_delay: bool | None = None
    first_weekday: int | None = Field(default=None, ge=0, le=6)
    animations: bool | None = None
    hide_completed: bool | None = None
    oldest_first: bool | None = None


class LoopDatabaseImport(BaseModel):
    filename: str = Field(default="loop.db", max_length=200)
    content_base64: str = Field(min_length=1, max_length=70_000_000)


class CategoryRename(BaseModel):
    old_name: str = Field(min_length=1, max_length=60)
    new_name: str = Field(min_length=1, max_length=60)


class CheckinToggle(BaseModel):
    habit_id: str = Field(min_length=1, max_length=80)
    date: str = Field(min_length=10, max_length=10)
    note: str = Field(default="", max_length=500)


class FitnessCreate(BaseModel):
    occurred_on: str | None = None
    activity: str = Field(default="运动", max_length=60)
    minutes: int = Field(ge=1, le=1440)
    intensity: Literal["低", "中", "高"] = "中"
    note: str = Field(default="", max_length=1000)


class TransactionCreate(BaseModel):
    occurred_on: str | None = None
    kind: Literal["income", "expense"]
    amount: float = Field(gt=0)
    category: str = Field(default="其他", max_length=50)
    note: str = Field(default="", max_length=1000)


class BudgetUpdate(BaseModel):
    monthly_limit: float = Field(ge=0)


class MoodUpsert(BaseModel):
    mood_date: str | None = None
    mood: int = Field(ge=1, le=5)
    energy: int = Field(ge=1, le=5)
    sleep_hours: float | None = Field(default=None, ge=0, le=24)
    note: str = Field(default="", max_length=3000)
    tags: list[str] = Field(default_factory=list, max_length=8)


class TopicSave(BaseModel):
    title: str = Field(min_length=1, max_length=180)
    url: str = Field(min_length=8, max_length=500)
    source: str = Field(default="", max_length=80)
    published_at: str = Field(default="", max_length=64)


class ShowCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    kind: Literal["剧集", "电影", "动漫", "综艺", "纪录片", "其他"] = "剧集"
    status: Literal["want", "watching", "finished", "dropped"] = "want"
    progress_current: int = Field(default=0, ge=0)
    progress_total: int | None = Field(default=None, ge=0)
    platform: str = Field(default="", max_length=80)
    rating: int | None = Field(default=None, ge=1, le=5)
    note: str = Field(default="", max_length=2000)


class ShowUpdate(BaseModel):
    status: Literal["want", "watching", "finished", "dropped"] | None = None
    progress_current: int | None = Field(default=None, ge=0)
    progress_total: int | None = Field(default=None, ge=0)
    rating: int | None = Field(default=None, ge=1, le=5)
    note: str | None = Field(default=None, max_length=2000)


def _service():
    return get_container().life


def _raise(exc: LifeError) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": str(exc)},
    ) from exc


@router.get("/overview")
def overview(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return _service().overview(user)


@router.post("/habits")
def create_habit_record(
    payload: HabitRecordCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_habit_record(user, payload.model_dump())
    except LifeError as exc:
        _raise(exc)


@router.get("/habits")
def list_habits(
    days: int = Query(default=14, ge=1, le=365),
    query: str = Query(default="", max_length=200),
    category: str = Query(default="", max_length=60),
    status: Literal["all", "completed", "pending", "archived"] = "all",
    sort: Literal["manual", "name", "color", "score", "status"] = "manual",
    show_archived: bool = False,
    hide_completed: bool = False,
    hide_entered: bool = False,
    end: str | None = None,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().list_habits(
            user,
            days=days,
            query=query,
            category=category,
            status=status,
            sort=sort,
            show_archived=show_archived,
            hide_completed=hide_completed,
            hide_entered=hide_entered,
            end=end,
        )
    except LifeError as exc:
        _raise(exc)


@router.get("/habits/preferences")
def habit_preferences(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().habit_preferences(user)


@router.put("/habits/preferences")
def update_habit_preferences(
    payload: HabitPreferencesUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().update_habit_preferences(
            user,
            payload.model_dump(exclude_unset=True),
        )
    except LifeError as exc:
        _raise(exc)


@router.get("/habits/export.json")
def export_habits_json(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().export_habit_json(user)


@router.get("/habits/export.csv")
def export_habits_csv(
    user: AuthUser = Depends(get_current_user),
) -> Response:
    return Response(
        content=_service().export_habit_csv(user),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="studyforge-habits.zip"'},
    )


@router.post("/habits/import/loop")
def import_loop_database(
    payload: LoopDatabaseImport,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        content = base64.b64decode(payload.content_base64, validate=True)
        return _service().import_loop_database(user, content)
    except (ValueError, LifeError) as exc:
        if isinstance(exc, LifeError):
            _raise(exc)
        raise HTTPException(status_code=422, detail={"message": "文件编码无效"}) from exc


@router.post("/habits/import")
def import_habit_backup(
    payload: LoopDatabaseImport,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        content = base64.b64decode(payload.content_base64, validate=True)
        return _service().import_habit_backup(user, payload.filename, content)
    except (ValueError, LifeError) as exc:
        if isinstance(exc, LifeError):
            _raise(exc)
        raise HTTPException(status_code=422, detail={"message": "文件编码无效"}) from exc


@router.post("/habits/import/json")
def import_habits_json(
    payload: dict[str, Any],
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().import_habit_json(user, payload)
    except LifeError as exc:
        _raise(exc)


@router.put("/habits/categories")
def rename_habit_category(
    payload: CategoryRename,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        updated = _service().rename_category(user, payload.old_name, payload.new_name)
    except LifeError as exc:
        _raise(exc)
    return {"updated": updated}


@router.post("/habits/archive")
def archive_habit_records(
    payload: HabitArchiveRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    if not _service().archive_habits(user, payload.ids, payload.archived):
        raise HTTPException(status_code=404, detail={"message": "部分习惯不存在"})
    return {"updated": len(payload.ids), "archived": payload.archived}


@router.post("/habits/reorder")
def reorder_habits(
    payload: HabitIdsRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        ids = _service().reorder_habits(user, payload.ids)
    except LifeError as exc:
        _raise(exc)
    return {"ids": ids}


@router.delete("/habits/bulk")
def delete_habits_bulk(
    payload: HabitIdsRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return {"deleted": _service().delete_habits_bulk(user, payload.ids)}


@router.get("/habits/{habit_id}")
def get_habit_record(
    habit_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().get_habit(user, habit_id)
    except LifeError as exc:
        _raise(exc)


@router.get("/habits/{habit_id}/detail")
def habit_detail(
    habit_id: str,
    end: str | None = None,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().habit_detail(user, habit_id, end=end)
    except LifeError as exc:
        _raise(exc)


@router.patch("/habits/{habit_id}")
def update_habit_record(
    habit_id: str,
    payload: HabitRecordUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().update_habit_record(
            user,
            habit_id,
            payload.model_dump(exclude_unset=True),
        )
    except LifeError as exc:
        _raise(exc)


@router.delete("/habits/{habit_id}")
def delete_habit_record(
    habit_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    if not _service().delete_habit(user, habit_id):
        raise HTTPException(status_code=404, detail={"message": "习惯不存在"})
    return {"deleted": True}


@router.get("/habits/{habit_id}/entries")
def habit_entries(
    habit_id: str,
    start: str = Query(min_length=10, max_length=10),
    end: str = Query(min_length=10, max_length=10),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().habit_entries(user, habit_id, start, end)
    except LifeError as exc:
        _raise(exc)


@router.put("/habits/{habit_id}/entries/{entry_date}")
def set_habit_entry(
    habit_id: str,
    entry_date: str,
    payload: HabitEntryUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().set_habit_entry(
            user,
            habit_id,
            entry_date,
            state=payload.state,
            numeric_value=payload.numeric_value,
            notes=payload.notes,
        )
    except LifeError as exc:
        _raise(exc)


@router.get("/checkins")
def checkins(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().checkins(user, month)
    except LifeError as exc:
        _raise(exc)


@router.post("/checkins/habits")
def create_habit(
    payload: HabitCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_habit(user, payload.name)
    except LifeError as exc:
        _raise(exc)


@router.delete("/checkins/habits/{habit_id}")
def delete_habit(
    habit_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    if not _service().delete_habit(user, habit_id):
        raise HTTPException(status_code=404, detail={"message": "打卡项不存在"})
    return {"deleted": True}


@router.post("/checkins/toggle")
def toggle_checkin(
    payload: CheckinToggle,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().toggle_checkin(
            user,
            habit_id=payload.habit_id,
            checkin_date=payload.date,
            note=payload.note,
        )
    except LifeError as exc:
        _raise(exc)


@router.get("/fitness")
def fitness(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return _service().fitness(user)


@router.post("/fitness")
def create_fitness(
    payload: FitnessCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_fitness(user, payload.model_dump())
    except LifeError as exc:
        _raise(exc)


@router.delete("/fitness/{item_id}")
def delete_fitness(
    item_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    if not _service().delete_fitness(user, item_id):
        raise HTTPException(status_code=404, detail={"message": "运动记录不存在"})
    return {"deleted": True}


@router.get("/finance")
def finance(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().finance(user, month)
    except LifeError as exc:
        _raise(exc)


@router.post("/finance/transactions")
def create_transaction(
    payload: TransactionCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_transaction(user, payload.model_dump())
    except LifeError as exc:
        _raise(exc)


@router.delete("/finance/transactions/{item_id}")
def delete_transaction(
    item_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    if not _service().delete_transaction(user, item_id):
        raise HTTPException(status_code=404, detail={"message": "收支记录不存在"})
    return {"deleted": True}


@router.put("/finance/budget")
def update_budget(
    payload: BudgetUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().set_budget(user, payload.monthly_limit)
    except LifeError as exc:
        _raise(exc)


@router.get("/moods")
def moods(
    days: int = Query(default=30, ge=7, le=366),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().moods(user, days)


@router.put("/moods")
def upsert_mood(
    payload: MoodUpsert,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().upsert_mood(user, payload.model_dump())
    except (LifeError, ValueError) as exc:
        if isinstance(exc, LifeError):
            _raise(exc)
        raise HTTPException(status_code=422, detail={"message": "心情记录参数无效"}) from exc


@router.get("/news")
def news(
    refresh: bool = Query(default=False),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    del user
    return _service().news(force=refresh)


@router.get("/trends")
def trends(
    refresh: bool = Query(default=False),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().trends(user, force=refresh)


@router.post("/trends/saved")
def save_topic(
    payload: TopicSave,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().save_topic(user, payload.model_dump())
    except LifeError as exc:
        _raise(exc)


@router.delete("/trends/saved/{item_id}")
def delete_saved_topic(
    item_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    if not _service().delete_saved_topic(user, item_id):
        raise HTTPException(status_code=404, detail={"message": "收藏热点不存在"})
    return {"deleted": True}


@router.get("/shows")
def shows(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return _service().shows(user)


@router.post("/shows")
def create_show(
    payload: ShowCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_show(user, payload.model_dump())
    except LifeError as exc:
        _raise(exc)


@router.patch("/shows/{item_id}")
def update_show(
    item_id: str,
    payload: ShowUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().update_show(
            user,
            item_id,
            payload.model_dump(exclude_unset=True),
        )
    except LifeError as exc:
        _raise(exc)


@router.delete("/shows/{item_id}")
def delete_show(
    item_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    if not _service().delete_show(user, item_id):
        raise HTTPException(status_code=404, detail={"message": "追剧记录不存在"})
    return {"deleted": True}
