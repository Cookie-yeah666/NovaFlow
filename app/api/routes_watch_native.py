"""Native NovaFlow movie-source API, kept separate from the legacy sidecar."""

from __future__ import annotations

from dataclasses import asdict
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.deps import get_container


router = APIRouter(prefix="/life/watch", tags=["追剧工作区"])
NATIVE_WATCH_VERSION = "2.24.1"
SUPPORTED_CONFIG_VERSION = 1


class SourceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    api_url: str = Field(min_length=8, max_length=1500)
    detail_url: str = Field(default="", max_length=1500)
    adult: bool = False
    selected: bool = True
    enabled: bool = True


class SourceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    api_url: str | None = Field(default=None, min_length=8, max_length=1500)
    detail_url: str | None = Field(default=None, max_length=1500)
    adult: bool | None = None
    selected: bool | None = None
    enabled: bool | None = None
    position: int | None = Field(default=None, ge=0)


class SourceTest(BaseModel):
    source_id: str = Field(default="", max_length=100)
    name: str = Field(default="测试来源", max_length=120)
    api_url: str = Field(default="", max_length=1500)
    detail_url: str = Field(default="", max_length=1500)


class SourceRestore(BaseModel):
    source: dict[str, Any]


class SubscriptionCreate(BaseModel):
    url: str = Field(min_length=8, max_length=1500)
    name: str = Field(default="", max_length=120)
    refresh_days: int | None = Field(default=None, ge=1, le=365)


class SubscriptionUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    enabled: bool | None = None
    refresh_days: int | None = Field(default=None, ge=1, le=365)


class PreferencesUpdate(BaseModel):
    autoplay_next: bool | None = None
    adult_filter: bool | None = None
    ad_filter: bool | None = None
    recommendation_source: str | None = None
    recommendation_source_touched: bool | None = None
    douban_categories: list[dict[str, Any]] | None = None
    subscription_urls: list[str] | None = None
    volume_boost: bool | None = None
    mini_progress_bar: bool | None = None
    auto_skip_segments: bool | None = None
    image_proxy_mode: str | None = None
    image_proxy_mode_touched: bool | None = None
    custom_image_proxy: str | None = None


class HistoryCreate(BaseModel):
    favorite_id: str = ""
    title: str = Field(min_length=1, max_length=300)
    source_id: str = ""
    vod_id: str = ""
    episode_index: int = Field(default=0, ge=0)
    position_seconds: float = Field(default=0, ge=0)
    duration_seconds: float = Field(default=0, ge=0)


class ProgressUpdate(BaseModel):
    favorite_id: str = ""
    title: str = Field(default="", max_length=300)
    source_id: str = ""
    vod_id: str = ""
    episode_index: int = Field(default=0, ge=0)
    position_seconds: float = Field(default=0, ge=0)
    duration_seconds: float = Field(default=0, ge=0)


class FavoriteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    cover: str = Field(default="", max_length=1000)
    description: str = Field(default="", max_length=30_000)
    type_name: str = Field(default="", max_length=120)
    year: str = Field(default="", max_length=20)
    region: str = Field(default="", max_length=80)
    remarks: str = Field(default="", max_length=200)
    note: str = Field(default="", max_length=2000)
    status: str = Field(default="want", max_length=20)
    source_id: str = Field(default="", max_length=100)
    vod_id: str = Field(default="", max_length=120)


class LiveChannelPayload(BaseModel):
    channel: dict[str, Any]
    selected: bool = True


class LocalImportPayload(BaseModel):
    sources: list[dict[str, Any]] = Field(default_factory=list)
    history: list[dict[str, Any]] = Field(default_factory=list)
    progress: list[dict[str, Any]] = Field(default_factory=list)
    preferences: dict[str, Any] = Field(default_factory=dict)


class ConfigImportPayload(BaseModel):
    version: int = Field(default=1, ge=1, le=10)
    preferences: dict[str, Any] = Field(default_factory=dict)
    sources: list[dict[str, Any]] = Field(default_factory=list, max_length=200)
    liveSources: list[dict[str, Any]] = Field(default_factory=list, max_length=100)


class LiveExportRequest(BaseModel):
    channels: list[dict[str, Any]] = Field(default_factory=list)


class LiveSourceCreate(BaseModel):
    name: str = Field(default="", max_length=120)
    url: str = Field(min_length=8, max_length=1500)
    epg: str = Field(default="", max_length=1500)


class LiveSourceUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    epg: str | None = Field(default=None, max_length=1500)
    enabled: bool | None = None
    selected: bool | None = None


class SkipMarkPayload(BaseModel):
    title_key: str = Field(min_length=1, max_length=300)
    segments: list[dict[str, Any]] = Field(default_factory=list)
    enabled: bool = True


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=120)
    source_ids: list[str] = Field(default_factory=list, max_length=200)
    adult_filter: bool = True
    max_pages: int = Field(default=5, ge=1, le=20)


class DetailRequest(BaseModel):
    source_id: str = Field(min_length=1, max_length=100)
    vod_id: str = Field(min_length=1, max_length=120)


class QualityItem(BaseModel):
    source_id: str = Field(min_length=1, max_length=100)
    vod_id: str = Field(min_length=1, max_length=120)
    episode_index: int = Field(default=0, ge=0)


class QualityRequest(BaseModel):
    items: list[QualityItem] = Field(min_length=1, max_length=50)


class LiveProbeRequest(BaseModel):
    channels: list[dict[str, Any]] = Field(min_length=1, max_length=200)


def _service():
    return get_container().watch_native


def _owner(user: AuthUser) -> str:
    return user.user_id or user.username or "anonymous"


def _not_found(message: str) -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={"code": "watch_not_found", "message": message},
    )


def _require_user(user: AuthUser) -> None:
    if user.anonymous:
        raise HTTPException(
            status_code=401,
            detail={"code": "watch_auth_required", "message": "请先登录 NovaFlow"},
        )


@router.get("/status")
def watch_status(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    owner = _owner(user)
    sources = _service().store.sources.list(owner)
    return {
        "enabled": True,
        "running": True,
        "configured": True,
        "status": "ok",
        "version": NATIVE_WATCH_VERSION,
        "source_revision": NATIVE_WATCH_VERSION,
        "error": "",
        "sources": len(sources),
        "selected_sources": sum(source.selected for source in sources),
        "features": [
            "search",
            "detail",
            "quality",
            "live",
            "epg",
            "favorites",
            "download",
        ],
    }


@router.get("/state")
def watch_state(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    owner = _owner(user)
    store = _service().store
    return {
        "preferences": asdict(store.preferences(owner)),
        "sources": _service().list_sources(owner),
        "history": store.history(owner),
        "progress": store.all_progress(owner),
        "live_sources": store.live_sources.list(owner),
        "live_favorites": store.live_favorites(owner),
        "live_recent": store.live_recent(owner),
    }


@router.get("/dashboard")
def watch_dashboard(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    owner = _owner(user)
    store = _service().store
    return {
        "status": "ok",
        "version": NATIVE_WATCH_VERSION,
        "preferences": asdict(store.preferences(owner)),
        "sources": _service().list_sources(owner),
        "history": store.history(owner),
        "progress": store.all_progress(owner),
        "favorites": store.favorites(owner),
        "live_sources": store.live_sources.list(owner),
        "live_favorites": store.live_favorites(owner),
        "live_recent": store.live_recent(owner),
    }


@router.get("/preferences")
def get_preferences(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    return asdict(_service().store.preferences(_owner(user)))


@router.put("/preferences")
def update_preferences(
    payload: PreferencesUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    try:
        saved = _service().store.save_preferences(
            _owner(user),
            payload.model_dump(exclude_unset=True),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return asdict(saved)


@router.get("/history")
def list_history(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    return {"items": _service().store.history(_owner(user))}


@router.post("/history")
def save_history(
    payload: HistoryCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    return _service().store.save_history(_owner(user), payload.model_dump())


@router.delete("/history/{history_id}")
def delete_history(
    history_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    if not _service().store.delete_history(_owner(user), history_id):
        raise _not_found("观看记录不存在")
    return {"deleted": True}


@router.delete("/history")
def clear_history(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    return {"deleted": _service().store.clear_history(_owner(user))}


@router.put("/progress")
def save_progress(
    payload: ProgressUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    try:
        return _service().store.save_progress(
            _owner(user),
            payload.model_dump(),
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_watch_progress", "message": str(exc)},
        ) from exc


@router.get("/favorites")
def list_favorites(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    return {"items": _service().store.favorites(_owner(user))}


@router.post("/favorites")
def add_favorite(
    payload: FavoriteCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    try:
        return _service().store.add_favorite(
            _owner(user),
            payload.model_dump(),
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_watch_favorite", "message": str(exc)},
        ) from exc


@router.delete("/favorites/{favorite_id}")
def remove_favorite(
    favorite_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    if not _service().store.remove_favorite(_owner(user), favorite_id):
        raise _not_found("影视收藏不存在")
    return {"deleted": True}


@router.post("/live/favorites")
def set_live_favorite(
    payload: LiveChannelPayload,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    item = _service().store.set_live_favorite(
        _owner(user),
        payload.channel,
        payload.selected,
    )
    return {"item": item}


@router.post("/live/recent")
def record_live_recent(
    payload: LiveChannelPayload,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    return {
        "item": _service().store.record_live_recent(
            _owner(user),
            payload.channel,
        )
    }


@router.get("/live/sources")
def list_live_sources(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    return {"items": _service().store.live_sources.list(_owner(user))}


@router.post("/live/sources")
def create_live_source(
    payload: LiveSourceCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    try:
        return _service().store.live_sources.create(
            _owner(user),
            url=payload.url,
            name=payload.name,
            epg=payload.epg,
        )
    except (ValueError, OSError) as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_live_source", "message": str(exc)},
        ) from exc


@router.patch("/live/sources/{source_id}")
def update_live_source(
    source_id: str,
    payload: LiveSourceUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    try:
        return _service().store.live_sources.update(
            _owner(user),
            source_id,
            payload.model_dump(exclude_unset=True),
        )
    except LookupError as exc:
        raise _not_found(str(exc)) from exc
    except (ValueError, OSError) as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_live_source", "message": str(exc)},
        ) from exc


@router.delete("/live/sources/{source_id}")
def delete_live_source(
    source_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    if not _service().store.live_sources.delete(_owner(user), source_id):
        raise _not_found("直播源不存在")
    return {"deleted": True}


@router.post("/live/export")
def export_live_playlist(
    payload: LiveExportRequest,
    user: AuthUser = Depends(get_current_user),
) -> PlainTextResponse:
    _require_user(user)
    lines = ["#EXTM3U"]
    for channel in payload.channels:
        url = str(channel.get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            continue
        name = str(channel.get("name") or "频道").replace('"', "'")
        group = str(channel.get("group") or "").replace('"', "'")
        lines.append(
            f'#EXTINF:-1 tvg-id="{channel.get("tvgId", "")}" '
            f'tvg-name="{channel.get("rawName", name)}" '
            f'tvg-logo="{channel.get("logo", "")}" '
            f'group-title="{group}",{name}'
        )
        lines.append(url)
    return PlainTextResponse(
        "\n".join(lines),
        media_type="audio/x-mpegurl",
        headers={"Content-Disposition": 'attachment; filename="novaflow-live.m3u"'},
    )


@router.post("/import-local")
def import_local_browser_state(
    payload: LocalImportPayload,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    owner = _owner(user)
    service = _service()
    before_sources = len(service.store.sources.list(owner))
    for source in payload.sources:
        try:
            service.store.sources.create(
                owner,
                {
                    "name": source.get("name") or "导入点播源",
                    "api_url": source.get("api_url") or source.get("url"),
                    "detail_url": source.get("detail_url") or source.get("detail") or "",
                    "adult": bool(source.get("adult") or source.get("isAdult")),
                    "selected": source.get("enabled", True) is not False,
                    "enabled": source.get("enabled", True) is not False,
                },
            )
        except (ValueError, OSError):
            continue
    after_sources = len(service.store.sources.list(owner))

    before_history = len(service.store.history(owner, limit=500))
    for item in payload.history:
        service.store.save_history(
            owner,
            {
                "title": item.get("title") or "未知视频",
                "source_id": item.get("sourceKey") or item.get("source_id") or "",
                "vod_id": item.get("vodId") or item.get("vod_id") or "",
                "episode_index": item.get("episodeIndex") or item.get("episode_index") or 0,
                "position_seconds": item.get("position") or item.get("position_seconds") or 0,
                "duration_seconds": item.get("duration") or item.get("duration_seconds") or 0,
            },
        )
    after_history = len(service.store.history(owner, limit=500))

    for item in payload.progress:
        service.store.save_progress(owner, item)
    if payload.preferences:
        service.store.save_preferences(owner, payload.preferences)
    return {
        "imported_sources": max(0, after_sources - before_sources),
        "imported_history": max(0, after_history - before_history),
        "imported_progress": len(payload.progress),
    }


@router.get("/skip-mark")
def get_skip_mark(
    title: str = Query(min_length=1, max_length=300),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    return {
        "item": _service().store.skip_mark(_owner(user), title),
    }


@router.put("/skip-mark")
def save_skip_mark(
    payload: SkipMarkPayload,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    return _service().store.save_skip_mark(
        _owner(user),
        payload.title_key,
        payload.model_dump(),
    )


@router.get("/sources")
def list_sources(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    return {"items": _service().list_sources(_owner(user))}


@router.post("/sources")
def create_source(
    payload: SourceCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    try:
        return _service().create_source(_owner(user), payload.model_dump())
    except (ValueError, OSError) as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_watch_source", "message": str(exc)},
        ) from exc


@router.patch("/sources/{source_id}")
def update_source(
    source_id: str,
    payload: SourceUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    try:
        return _service().update_source(
            _owner(user),
            source_id,
            payload.model_dump(exclude_unset=True),
        )
    except LookupError as exc:
        raise _not_found(str(exc)) from exc
    except (ValueError, OSError) as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_watch_source", "message": str(exc)},
        ) from exc


@router.delete("/sources/{source_id}")
def delete_source(
    source_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    snapshot = _service().delete_source(_owner(user), source_id)
    if snapshot is None:
        raise _not_found("点播源不存在")
    return {"deleted": True, **snapshot}


@router.post("/sources/restore")
def restore_source(
    payload: SourceRestore,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    try:
        return _service().restore_source(_owner(user), payload.model_dump())
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_watch_source", "message": str(exc)},
        ) from exc


@router.post("/sources/test")
def test_source(
    payload: SourceTest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    try:
        return _service().test_source(_owner(user), payload.model_dump())
    except LookupError as exc:
        raise _not_found(str(exc)) from exc
    except (ValueError, OSError) as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_watch_source", "message": str(exc)},
        ) from exc


@router.post("/search")
def search(
    payload: SearchRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    try:
        return _service().search(_owner(user), payload.model_dump())
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_watch_search", "message": str(exc)},
        ) from exc


@router.post("/search/stream")
async def search_stream(
    payload: SearchRequest,
    user: AuthUser = Depends(get_current_user),
) -> StreamingResponse:
    _require_user(user)

    async def lines():
        try:
            async for event in _service().stream_search(
                _owner(user),
                payload.model_dump(),
            ):
                yield (
                    json.dumps(event, ensure_ascii=False, separators=(",", ":"))
                    + "\n"
                )
        except ValueError as exc:
            yield (
                json.dumps(
                    {
                        "type": "error",
                        "error": str(exc),
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )

    return StreamingResponse(
        lines(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store"},
    )


@router.post("/detail")
def detail(
    payload: DetailRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    try:
        return _service().detail(
            _owner(user),
            payload.source_id,
            payload.vod_id,
        )
    except LookupError as exc:
        raise _not_found(str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_watch_detail", "message": str(exc)},
        ) from exc


@router.post("/quality")
def quality(
    payload: QualityRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    return _service().quality(
        _owner(user),
        [item.model_dump() for item in payload.items],
    )


@router.get("/recommendations")
def recommendations(
    source: str = Query(default="hot-list"),
    type_name: str = Query(default="movie", alias="type"),
    tag: str = Query(default="热门"),
    page_start: int = Query(default=0, ge=0),
    page_size: int = Query(default=20, ge=1, le=50),
    list_id: str = Query(default="douban_movie_weekly"),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    try:
        return _service().recommendation(
            source,
            type_name=type_name,
            tag=tag,
            page_start=page_start,
            page_size=page_size,
            list_id=list_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_watch_recommendation", "message": str(exc)},
        ) from exc


@router.get("/search/history")
def search_history(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    return {"items": _service().store.search_history(_owner(user))}


@router.delete("/search/history")
def clear_search_history(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    return {
        "deleted": _service().store.clear_search_history(_owner(user)),
    }


@router.get("/subscriptions")
def list_subscriptions(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    return {"items": _service().subscriptions.list(_owner(user))}


@router.post("/subscriptions")
def create_subscription(
    payload: SubscriptionCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    try:
        return _service().subscriptions.add(
            _owner(user),
            payload.url,
            name=payload.name,
            refresh_days=payload.refresh_days,
        )
    except (ValueError, OSError) as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_subscription", "message": str(exc)},
        ) from exc


@router.patch("/subscriptions/{subscription_id}")
def update_subscription(
    subscription_id: str,
    payload: SubscriptionUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    try:
        return _service().subscriptions.update(
            _owner(user),
            subscription_id,
            payload.model_dump(exclude_unset=True),
        )
    except LookupError as exc:
        raise _not_found(str(exc)) from exc


@router.delete("/subscriptions/{subscription_id}")
def delete_subscription(
    subscription_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    if not _service().subscriptions.delete(
        _owner(user),
        subscription_id,
    ):
        raise _not_found("订阅不存在")
    return {"deleted": True}


@router.post("/subscriptions/{subscription_id}/sync")
def sync_subscription(
    subscription_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    try:
        return _service().subscriptions.sync(
            _owner(user),
            subscription_id,
        )
    except LookupError as exc:
        raise _not_found(str(exc)) from exc
    except (ValueError, OSError) as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_subscription", "message": str(exc)},
        ) from exc


@router.get("/sources/export")
def export_sources(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    return _service().subscriptions.export(_owner(user))


@router.get("/config/export")
def export_watch_config(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    owner = _owner(user)
    service = _service()
    exported = service.subscriptions.export(owner)
    return {
        "version": 1,
        "preferences": asdict(service.store.preferences(owner)),
        "name": exported.get("name", "NovaFlow Watch Sources"),
        "sources": exported.get("sources", []),
        "liveSources": exported.get("liveSources", []),
    }


@router.post("/config/import")
def import_watch_config(
    payload: ConfigImportPayload,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    if payload.version != SUPPORTED_CONFIG_VERSION:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "unsupported_config_version",
                "message": (
                    f"仅支持配置版本 {SUPPORTED_CONFIG_VERSION}，"
                    f"收到版本 {payload.version}"
                ),
            },
        )
    owner = _owner(user)
    service = _service()
    applied_sources = 0
    skipped_sources = 0
    applied_live = 0
    skipped_live = 0
    skipped_by_reason: dict[str, int] = {}
    warnings: list[str] = []

    def skip(reason: str) -> None:
        skipped_by_reason[reason] = skipped_by_reason.get(reason, 0) + 1

    for source in payload.sources:
        before = len(service.store.sources.list(owner))
        try:
            service.store.sources.create(
                owner,
                {
                    "name": source.get("name") or "导入点播源",
                    "api_url": source.get("api_url") or source.get("url"),
                    "detail_url": source.get("detail_url")
                    or source.get("detail")
                    or "",
                    "adult": bool(
                        source.get("adult") or source.get("isAdult")
                    ),
                    "selected": source.get("enabled", True) is not False,
                    "enabled": source.get("enabled", True) is not False,
                },
            )
            after = len(service.store.sources.list(owner))
            if after > before:
                applied_sources += 1
            else:
                skipped_sources += 1
                skip("duplicate")
        except (ValueError, OSError):
            skipped_sources += 1
            skip("invalid_url")
    for source in payload.liveSources:
        before = len(service.store.live_sources.list(owner))
        try:
            service.store.live_sources.create(
                owner,
                url=str(source.get("url") or ""),
                name=str(source.get("name") or ""),
                epg=str(source.get("epg") or ""),
            )
            after = len(service.store.live_sources.list(owner))
            if after > before:
                applied_live += 1
            else:
                skipped_live += 1
                skip("duplicate_live")
        except (ValueError, OSError):
            skipped_live += 1
            skip("invalid_live_url")
    preferences_applied = False
    if payload.preferences:
        try:
            service.store.save_preferences(owner, payload.preferences)
            preferences_applied = True
        except ValueError as exc:
            warnings.append(f"设置未导入：{str(exc)[:200]}")
    for reason, count in skipped_by_reason.items():
        warnings.append(f"{count} 条配置因 {reason} 被跳过")
    return {
        "applied_sources": applied_sources,
        "skipped_sources": skipped_sources,
        "applied_live_sources": applied_live,
        "skipped_live_sources": skipped_live,
        "skipped_by_reason": skipped_by_reason,
        "preferences_applied": preferences_applied,
        "warnings": warnings,
    }


@router.post("/migrate-legacy-shows")
def migrate_legacy_shows(
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    owner = _owner(user)
    store = _service().store
    migrated = store.migrate_legacy_shows(owner)
    favorites = store.favorites(owner)
    legacy_remaining = sum(
        1 for item in favorites if str(item.get("legacy_show_id") or "")
    )
    return {
        "migrated": migrated,
        "duplicates": 0 if migrated else len(favorites),
        "legacy_remaining": legacy_remaining,
        "warnings": (
            []
            if migrated
            else ["没有新的旧片单需要迁移；现有影视收藏保持不变。"]
        ),
    }


@router.get("/proxy", include_in_schema=False)
async def proxy_media(
    request: Request,
    url: str = Query(min_length=8),
    user: AuthUser = Depends(get_current_user),
):
    _require_user(user)
    try:
        return await _service().open_stream(
            url,
            dict(request.headers),
            kind="point",
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=403,
            detail={"code": "watch_proxy_rejected", "message": str(exc)},
        ) from exc


@router.get("/live/stream", include_in_schema=False)
async def proxy_live(
    request: Request,
    url: str = Query(min_length=8),
    user: AuthUser = Depends(get_current_user),
):
    _require_user(user)
    try:
        return await _service().open_stream(
            url,
            dict(request.headers),
            kind="live",
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=403,
            detail={"code": "watch_proxy_rejected", "message": str(exc)},
        ) from exc


@router.get("/live/playlist")
def live_playlist(
    url: str = Query(min_length=8),
    name: str = Query(default="", max_length=120),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    try:
        return _service().live_playlist(url, name=name)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_live_playlist", "message": str(exc)},
        ) from exc


@router.get("/live/epg")
def live_epg(
    url: str = Query(min_length=8),
    channel: str = Query(min_length=1, max_length=120),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    try:
        return _service().live_epg(url, channel)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_live_epg", "message": str(exc)},
        ) from exc


@router.post("/live/probe")
def live_probe(
    payload: LiveProbeRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_user(user)
    return {
        "items": _service().probe_live(
            _owner(user),
            payload.channels,
        )
    }
