from __future__ import annotations

from fastapi import APIRouter, Request

router = APIRouter(prefix="/runtime", tags=["runtime"])


@router.get("/status", summary="当前运行角色与能力边界")
def runtime_status(request: Request) -> dict:
    return request.app.state.runtime_policy.status()
