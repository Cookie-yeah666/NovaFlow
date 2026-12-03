from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.deps import get_container
from app.office.service import OfficeError


router = APIRouter(prefix="/office", tags=["校园事务"])


class OfficeSessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=80)


class OfficeChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = None


class OfficeWorkflowStart(BaseModel):
    workflow_type: Literal["card_reissue", "network_repair", "leave_request"]
    student_id: str | None = None
    campus: str = Field(min_length=1, max_length=30)
    session_id: str | None = None
    description: str = ""
    repair_category: str = "网络"
    leave_days: int | None = Field(default=None, ge=1, le=30)
    reason: str = ""


class OfficeConfirm(BaseModel):
    action: Literal["confirm", "cancel"]


class OfficeApprovalAction(BaseModel):
    note: str = Field(default="", max_length=2000)


class OfficeHandoffResolve(BaseModel):
    note: str = Field(min_length=2, max_length=2000)
    result: Literal["completed", "cancelled"] = "completed"


class OfficeNotificationRead(BaseModel):
    notification_id: str | None = None


class OfficeLostFoundCreate(BaseModel):
    kind: Literal["lost", "found"]
    campus: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=2000)
    category: str = Field(default="其他", max_length=40)
    keywords: str = Field(default="", max_length=200)
    place: str = Field(default="", max_length=120)
    contact: str = Field(default="", max_length=120)
    image_data: str = Field(default="", max_length=3_000_000)


class OfficeFeedbackCreate(BaseModel):
    category: str = Field(default="其他", max_length=40)
    content: str = Field(min_length=2, max_length=3000)
    anonymous: bool = False


def _service():
    return get_container().office


def _raise(exc: OfficeError) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": str(exc)},
    ) from exc


@router.get("/overview")
def overview(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return _service().overview(user)


@router.get("/sessions")
def list_sessions(
    limit: int = Query(default=50, ge=1, le=200),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    items = _service().list_sessions(user, limit=limit)
    return {"items": items, "total": len(items)}


@router.post("/sessions")
def create_session(
    payload: OfficeSessionCreate | None = None,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().create_session(
        user,
        payload.title if payload and payload.title else "新的校园事务会话",
    )


@router.get("/sessions/{session_id}")
def get_session(
    session_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().get_session(user, session_id)
    except OfficeError as exc:
        _raise(exc)


@router.delete("/sessions/{session_id}")
def delete_session(
    session_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return {"deleted": _service().delete_session(user, session_id)}
    except OfficeError as exc:
        _raise(exc)


@router.get("/sessions/{session_id}/messages")
def session_messages(
    session_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        session = _service().get_session(user, session_id)
        return {"items": session["messages"], "total": len(session["messages"])}
    except OfficeError as exc:
        _raise(exc)


@router.post("/chat/send")
def send_office_message(
    payload: OfficeChatRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().send_message(
            user,
            message=payload.message,
            session_id=payload.session_id,
        )
    except OfficeError as exc:
        _raise(exc)


@router.post("/workflows/start")
def start_workflow(
    payload: OfficeWorkflowStart,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    fields = payload.model_dump(
        exclude={"workflow_type", "session_id"},
        exclude_none=False,
    )
    try:
        return _service().start_workflow(
            user,
            workflow_type=payload.workflow_type,
            fields=fields,
            session_id=payload.session_id,
        )
    except OfficeError as exc:
        _raise(exc)


@router.get("/workorders")
def list_workorders(
    status: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    items = _service().list_workorders(user, status=status, limit=limit)
    counts: dict[str, int] = {}
    for item in items:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return {"items": items, "total": len(items), "counts": counts}


@router.get("/workorders/{workorder_id}")
def get_workorder(
    workorder_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().get_workorder(user, workorder_id)
    except OfficeError as exc:
        _raise(exc)


@router.post("/workorders/{workorder_id}/confirm")
def confirm_workorder(
    workorder_id: str,
    payload: OfficeConfirm,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().confirm_workorder(user, workorder_id, payload.action)
    except OfficeError as exc:
        _raise(exc)


@router.get("/approvals/queue")
def approval_queue(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    try:
        items = _service().approval_queue(user)
        return {"items": items, "total": len(items)}
    except OfficeError as exc:
        _raise(exc)


@router.post("/approvals/{workorder_id}/approve")
def approve(
    workorder_id: str,
    payload: OfficeApprovalAction,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().act_on_approval(
            user,
            workorder_id,
            approved=True,
            note=payload.note,
        )
    except OfficeError as exc:
        _raise(exc)


@router.post("/approvals/{workorder_id}/reject")
def reject(
    workorder_id: str,
    payload: OfficeApprovalAction,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().act_on_approval(
            user,
            workorder_id,
            approved=False,
            note=payload.note,
        )
    except OfficeError as exc:
        _raise(exc)


@router.post("/approvals/{workorder_id}/withdraw")
def withdraw(
    workorder_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().withdraw_leave(user, workorder_id)
    except OfficeError as exc:
        _raise(exc)


@router.post("/approvals/{workorder_id}/return")
def return_from_leave(
    workorder_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().return_from_leave(user, workorder_id)
    except OfficeError as exc:
        _raise(exc)


@router.get("/handoff/queue")
def handoff_queue(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    try:
        items = _service().handoff_queue(user)
        return {"items": items, "total": len(items)}
    except OfficeError as exc:
        _raise(exc)


@router.post("/handoff/{workorder_id}/claim")
def claim_handoff(
    workorder_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().claim_handoff(user, workorder_id)
    except OfficeError as exc:
        _raise(exc)


@router.post("/handoff/{workorder_id}/resolve")
def resolve_handoff(
    workorder_id: str,
    payload: OfficeHandoffResolve,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().resolve_handoff(
            user,
            workorder_id,
            note=payload.note,
            result_status=payload.result,
        )
    except OfficeError as exc:
        _raise(exc)


@router.get("/notifications")
def notifications(
    limit: int = Query(default=30, ge=1, le=100),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().list_notifications(user, limit=limit)


@router.post("/notifications/read")
def read_notifications(
    payload: OfficeNotificationRead | None = None,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().mark_notifications_read(
        user,
        payload.notification_id if payload else None,
    )


@router.get("/knowledge")
def knowledge_documents(
    category: str = Query(default="", max_length=30),
) -> dict[str, Any]:
    return _service().knowledge_documents(category)


@router.get("/knowledge/search")
def knowledge_search(
    q: str = Query(min_length=1, max_length=200),
    limit: int = Query(default=6, ge=1, le=20),
) -> dict[str, Any]:
    return _service().knowledge_search(q, limit=limit)


@router.get("/knowledge/{doc_id}")
def knowledge_document(doc_id: str) -> dict[str, Any]:
    try:
        return _service().knowledge_document(doc_id)
    except OfficeError as exc:
        _raise(exc)


@router.get("/lost-found")
def list_lost_found(
    campus: str = "",
    kind: str = "",
    q: str = "",
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().list_lost_found(user, campus=campus, kind=kind, query=q)


@router.post("/lost-found")
def create_lost_found(
    payload: OfficeLostFoundCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_lost_found(
            user,
            kind=payload.kind,
            campus=payload.campus,
            title=payload.title,
            description=payload.description,
            category=payload.category,
            keywords=payload.keywords,
            place=payload.place,
            contact=payload.contact,
            image_data=payload.image_data,
        )
    except OfficeError as exc:
        _raise(exc)


@router.post("/lost-found/{item_id}/close")
def close_lost_found(
    item_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().close_lost_found(user, item_id)
    except OfficeError as exc:
        _raise(exc)


@router.get("/feedback")
def list_feedback(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return _service().list_feedback(user)


@router.post("/feedback")
def create_feedback(
    payload: OfficeFeedbackCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _service().create_feedback(
            user,
            category=payload.category,
            content=payload.content,
            anonymous=payload.anonymous,
        )
    except OfficeError as exc:
        _raise(exc)


@router.get("/audit/recent")
def recent_audit(
    limit: int = Query(default=120, ge=1, le=500),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().recent_audit(user, limit=limit)


@router.get("/directory")
def office_directory(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    try:
        return _service().directory(user)
    except OfficeError as exc:
        _raise(exc)


@router.get("/evaluation")
def office_evaluation(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    try:
        return _service().evaluation(user)
    except OfficeError as exc:
        _raise(exc)


@router.get("/system/status")
def office_system_status(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    try:
        return _service().system_status(user)
    except OfficeError as exc:
        _raise(exc)
