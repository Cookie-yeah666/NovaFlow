"""Same-origin API surface for the native NovaFlow watch workspace."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser


router = APIRouter(prefix="/watch", tags=["追剧"])
media_router = APIRouter(tags=["追剧媒体"])
LIBRETV_VERSION = "2.24.1"


def _require_authenticated_media_user(user: AuthUser) -> None:
    if user.anonymous:
        raise HTTPException(status_code=401, detail="请先登录 NovaFlow")


@router.get("/config")
def watch_config(
    request: Request,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    del user
    runtime = request.app.state.libretv_runtime
    status = runtime.status()
    if (
        status.get("enabled")
        and status.get("configured")
        and not status.get("running")
    ):
        ensure_started = getattr(runtime, "ensure_started", None)
        if callable(ensure_started):
            ensure_started()
        else:
            runtime.start()
        status = runtime.status()
    return {
        "enabled": bool(status.get("enabled")),
        "running": bool(status.get("running")),
        "configured": bool(status.get("configured")),
        "source_revision": LIBRETV_VERSION,
        "error": str(status.get("error") or ""),
    }


@router.api_route(
    "/backend/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    include_in_schema=False,
)
async def watch_backend(
    request: Request,
    path: str,
    user: AuthUser = Depends(get_current_user),
) -> Response:
    _require_authenticated_media_user(user)
    return await request.app.state.libretv_runtime.proxy(request, f"api/{path}")


@media_router.get("/api/proxy", include_in_schema=False)
async def proxy_media(
    request: Request,
    user: AuthUser = Depends(get_current_user),
) -> Response:
    _require_authenticated_media_user(user)
    return await request.app.state.libretv_runtime.proxy(request, "api/proxy")


@media_router.get("/api/proxy/{path:path}", include_in_schema=False)
async def proxy_media_path(
    request: Request,
    path: str,
    user: AuthUser = Depends(get_current_user),
) -> Response:
    _require_authenticated_media_user(user)
    return await request.app.state.libretv_runtime.proxy(request, f"api/proxy/{path}")


@media_router.get("/api/live/stream", include_in_schema=False)
async def proxy_live_media(
    request: Request,
    user: AuthUser = Depends(get_current_user),
) -> Response:
    _require_authenticated_media_user(user)
    return await request.app.state.libretv_runtime.proxy(request, "api/live/stream")


@media_router.get("/api/live/stream/{path:path}", include_in_schema=False)
async def proxy_live_media_path(
    request: Request,
    path: str,
    user: AuthUser = Depends(get_current_user),
) -> Response:
    del user
    return await request.app.state.libretv_runtime.proxy(
        request,
        f"api/live/stream/{path}",
    )
