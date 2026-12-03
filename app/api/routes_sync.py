from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser

router = APIRouter(prefix="/sync", tags=["sync"])


class SyncEnqueue(BaseModel):
    entity_type: str = Field(min_length=1, max_length=80)
    entity_id: str = Field(min_length=1, max_length=160)
    project_id: str = Field(default="", max_length=160)
    payload: dict[str, Any]
    idempotency_key: str = Field(min_length=1, max_length=160)
    deleted_at: str = Field(default="", max_length=80)


class RemoteRecord(BaseModel):
    entity_type: str = Field(min_length=1, max_length=80)
    entity_id: str = Field(min_length=1, max_length=160)
    project_id: str = Field(default="", max_length=160)
    revision: int = Field(ge=1)
    payload: dict[str, Any]
    deleted_at: str = Field(default="", max_length=80)
    device_id: str = Field(default="remote", max_length=160)


def _service():
    from app.deps import get_container

    return get_container().sync


@router.get("/status")
def status(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return {
        "device_id": _service().device_id,
        "pending": len(_service().pending(user.user_id)),
        "conflicts": len(_service().conflicts(user.user_id)),
    }


@router.post("/outbox")
def enqueue(payload: SyncEnqueue, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    try:
        return _service().enqueue(owner_id=user.user_id, **payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/outbox")
def outbox(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return {"items": _service().pending(user.user_id)}


@router.post("/remote")
def apply_remote(payload: RemoteRecord, user: AuthUser = Depends(get_current_user)):
    try:
        return _service().apply_remote(
            owner_id=user.user_id,
            **payload.model_dump(),
        )
    except ValueError as exc:
        code = getattr(exc, "code", "sync_conflict")
        raise HTTPException(
            status_code=409,
            detail={"code": code, "message": str(exc)},
        ) from exc


@router.get("/pull")
def pull(
    cursor: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=1000),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _service().pull(user.user_id, cursor=cursor, limit=limit)


@router.get("/conflicts")
def conflicts(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return {"items": _service().conflicts(user.user_id)}
