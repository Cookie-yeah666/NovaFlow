from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.demo.service import DemoService

router = APIRouter(prefix="/demo", tags=["NovaFlow Demo"])


def _service() -> DemoService:
    from app.main import demo_service

    return demo_service


class CopilotRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    source_ids: list[str] | None = None


class AnswerRequest(BaseModel):
    question_id: str
    answer: str = Field(min_length=1, max_length=8)


class SavePaperRequest(BaseModel):
    paper_id: str


class DataProfileRequest(BaseModel):
    csv_text: str = Field(min_length=1, max_length=200_000)


class WorkflowRequest(BaseModel):
    kind: Literal["review", "course"] = "review"
    topic: str = Field(min_length=1, max_length=120)


class ActionRequest(BaseModel):
    kind: Literal["note", "task"]
    title: str = Field(min_length=1, max_length=120)
    content: str = Field(default="", max_length=4000)
    source: str = Field(default="", max_length=300)


class LiteratureNoteRequest(BaseModel):
    paper_id: str
    content: str = Field(min_length=1, max_length=2000)
    section: Literal["question", "method", "evidence", "limitation"] = "method"


class DataCleanRequest(BaseModel):
    csv_text: str = Field(min_length=1, max_length=200_000)
    operations: list[
        Literal["remove_duplicates", "fill_missing_mean"]
    ] = ["remove_duplicates", "fill_missing_mean"]


class FocusStartRequest(BaseModel):
    task_title: str = Field(min_length=1, max_length=120)
    planned_minutes: int = Field(default=25, ge=1, le=180)


class FocusStopRequest(BaseModel):
    elapsed_seconds: int = Field(ge=0, le=86_400)


class CareerProjectRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class StudyPackRequest(BaseModel):
    document_id: str


@router.get("/bootstrap")
def bootstrap(user: AuthUser = Depends(get_current_user)) -> dict:
    return _service().bootstrap(user.model_dump())


@router.post("/copilot")
def copilot(payload: CopilotRequest) -> dict:
    return _service().ask(payload.question, payload.source_ids)


@router.post("/study-packs")
def create_study_pack(
    payload: StudyPackRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    try:
        return _service().create_study_pack(user.user_id, payload.document_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="资料不存在") from exc


@router.post("/practice/answer")
def answer_question(
    payload: AnswerRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    try:
        return _service().answer_question(
            user.user_id, payload.question_id, payload.answer
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="题目不存在") from exc


@router.get("/literature/search")
def search_literature(
    q: str = Query(default="", max_length=100),
    user: AuthUser = Depends(get_current_user),
) -> dict:
    return _service().search_literature(user.user_id, q)


@router.post("/literature/save")
def save_literature(
    payload: SavePaperRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    try:
        return _service().save_literature(user.user_id, payload.paper_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="论文不存在") from exc


@router.post("/literature/notes")
def add_literature_note(
    payload: LiteratureNoteRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    try:
        return _service().add_literature_note(
            user.user_id,
            payload.paper_id,
            payload.content,
            payload.section,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="论文不存在") from exc


@router.post("/literature/review")
def literature_review(user: AuthUser = Depends(get_current_user)) -> dict:
    return _service().literature_review(user.user_id)


@router.post("/data/profile")
def data_profile(
    payload: DataProfileRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    try:
        return _service().remember_dataset(
            user.user_id,
            payload.csv_text,
            "uploaded-data.csv",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/data/clean")
def data_clean(
    payload: DataCleanRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    try:
        return _service().clean_csv(
            user.user_id,
            payload.csv_text,
            payload.operations,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/workflow")
def run_workflow(
    payload: WorkflowRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    return _service().run_workflow(user.user_id, payload.kind, payload.topic)


@router.post("/actions")
def create_action(
    payload: ActionRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    try:
        return _service().create_action(
            user.user_id,
            payload.kind,
            payload.title,
            payload.content,
            payload.source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/tasks/{task_id}/toggle")
def toggle_task(
    task_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    try:
        return _service().toggle_task(user.user_id, task_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="任务不存在") from exc


@router.post("/focus/start")
def start_focus(
    payload: FocusStartRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    return _service().start_focus(
        user.user_id,
        payload.task_title,
        payload.planned_minutes,
    )


@router.post("/focus/stop")
def stop_focus(
    payload: FocusStopRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    try:
        return _service().stop_focus(user.user_id, payload.elapsed_seconds)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/career/project")
def create_career_project(
    payload: CareerProjectRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    try:
        return _service().create_career_project(user.user_id, payload.title)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/project/report", response_class=PlainTextResponse)
def project_report(user: AuthUser = Depends(get_current_user)) -> PlainTextResponse:
    service = _service()
    markdown = service.project_report(user.user_id)
    return PlainTextResponse(
        markdown,
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="novaflow-project.md"',
        },
    )

