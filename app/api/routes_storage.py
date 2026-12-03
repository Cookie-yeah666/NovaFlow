from __future__ import annotations

from fastapi import APIRouter, Request

router = APIRouter(prefix="/storage", tags=["storage"])


@router.get("/status", summary="本地存储边界与兼容状态")
def storage_status(request: Request) -> dict:
    from app.deps import get_container

    return get_container().storage.status()
