"""Use cases for the native NovaFlow watch workspace."""

from __future__ import annotations

from dataclasses import asdict
from time import monotonic
from typing import Any

from app.life.watch.models import WatchSource
from app.life.watch.safety import SafeHttpClient
from app.life.watch.sources import CmsSourceAdapter
from app.life.watch.search import WatchSearchService
from app.life.watch.quality import QualityProbe
from app.life.watch.live import LiveProbe, parse_live_playlist, parse_xmltv
from app.life.watch.recommendations import RecommendationService
from app.life.watch.subscriptions import SourceSubscriptionService
from app.life.watch.streaming import WatchStreamProxy
from app.life.watch.store import WatchStore


class WatchService:
    def __init__(
        self,
        store: WatchStore,
        *,
        safe_client: SafeHttpClient | None = None,
    ) -> None:
        self.store = store
        self.safe_client = safe_client or SafeHttpClient()
        self.adapter = CmsSourceAdapter(self.safe_client)
        self.search_service = WatchSearchService(self.store, self.adapter)
        self.quality_probe = QualityProbe(
            self.store,
            self.adapter,
            self.safe_client,
        )
        self.recommendations = RecommendationService(
            self.store,
            self.safe_client,
        )
        self.subscriptions = SourceSubscriptionService(
            self.store,
            self.safe_client,
        )
        self.stream_proxy = WatchStreamProxy()
        self.live_probe = LiveProbe(self.store, self.safe_client)

    def list_sources(self, owner: str) -> list[dict[str, Any]]:
        return [asdict(source) for source in self.store.sources.list(owner)]

    def create_source(
        self,
        owner: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        return asdict(self.store.sources.create(owner, payload))

    def update_source(
        self,
        owner: str,
        source_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        return asdict(self.store.sources.update(owner, source_id, payload))

    def delete_source(
        self,
        owner: str,
        source_id: str,
    ) -> dict[str, Any] | None:
        return self.store.sources.delete(owner, source_id)

    def restore_source(
        self,
        owner: str,
        snapshot: dict[str, Any],
    ) -> dict[str, Any]:
        return asdict(self.store.sources.restore(owner, snapshot))

    def _source_for_test(
        self,
        owner: str,
        payload: dict[str, Any],
    ) -> WatchSource:
        source_id = str(payload.get("source_id") or "").strip()
        if source_id:
            source = self.store.sources.get(owner, source_id)
            if source is None:
                raise LookupError("点播源不存在")
            return source
        return self.store.sources.create(owner, payload)

    def test_source(
        self,
        owner: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        source = self._source_for_test(owner, payload)
        started = monotonic()
        ok = True
        error = ""
        try:
            self.adapter.search(source, "测试", 1)
        except Exception as exc:  # noqa: BLE001
            ok = False
            error = str(exc)[:500]
        latency_ms = max(0, round((monotonic() - started) * 1000))
        health = self.store.sources.record_health(
            owner,
            source.id,
            ok,
            latency_ms,
            error,
        )
        return {
            "ok": ok,
            "latency_ms": latency_ms,
            "error": error,
            "source": asdict(source),
            "health": asdict(health),
        }

    def search(
        self,
        owner: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        page = self.search_service.search(
            owner,
            str(payload.get("query") or ""),
            list(payload.get("source_ids") or []),
            bool(payload.get("adult_filter", True)),
            max_pages=int(payload.get("max_pages") or 5),
        )
        return {
            "query": page.query,
            "results": [asdict(item) for item in page.results],
            "failures": [asdict(failure) for failure in page.failures],
            "searched_sources": page.searched_sources,
        }

    async def stream_search(
        self,
        owner: str,
        payload: dict[str, Any],
    ):
        async for event in self.search_service.stream(
            owner,
            str(payload.get("query") or ""),
            list(payload.get("source_ids") or []),
            bool(payload.get("adult_filter", True)),
            max_pages=int(payload.get("max_pages") or 5),
        ):
            yield event

    def detail(
        self,
        owner: str,
        source_id: str,
        vod_id: str,
    ) -> dict[str, Any]:
        source = self.store.sources.get(owner, source_id)
        if source is None:
            raise LookupError("点播源不存在")
        detail = self.adapter.detail(source, vod_id)
        return {
            "episodes": [asdict(episode) for episode in detail.episodes],
            "video_info": detail.video_info,
        }

    def quality(
        self,
        owner: str,
        items: list[dict[str, Any]],
    ) -> dict[str, Any]:
        from app.life.watch.models import ProbeItem

        probe_items = [
            ProbeItem(
                source_id=str(item.get("source_id") or ""),
                vod_id=str(item.get("vod_id") or ""),
                episode_index=int(item.get("episode_index") or 0),
            )
            for item in items
        ]
        results = self.quality_probe.probe(owner, probe_items)
        return {"items": [asdict(result) for result in results]}

    def recommendation(
        self,
        source: str,
        *,
        type_name: str = "movie",
        tag: str = "热门",
        page_start: int = 0,
        page_size: int = 20,
        list_id: str = "douban_movie_weekly",
    ) -> dict[str, Any]:
        if source == "douban":
            return self.recommendations.douban(
                type_name,
                tag,
                page_start,
                page_size,
            )
        if source == "bangumi":
            return self.recommendations.bangumi()
        if source == "hot-list":
            return self.recommendations.hot_list(list_id)
        raise ValueError("推荐来源无效")

    async def open_stream(
        self,
        target_url: str,
        headers: dict[str, str],
        *,
        kind: str,
    ):
        return await self.stream_proxy.open(
            target_url,
            headers,
            kind=kind,
        )

    def live_playlist(self, url: str, *, name: str = "") -> dict[str, Any]:
        response = self.safe_client.get_bytes(
            url,
            max_bytes=4 * 1024 * 1024,
            timeout=15,
            headers={"Accept": "application/x-mpegURL,text/plain,*/*"},
        )
        playlist = parse_live_playlist(response.text, url)
        if name and not playlist.get("name"):
            playlist["name"] = name
        return playlist

    def live_epg(
        self,
        url: str,
        channel_id: str,
    ) -> dict[str, Any]:
        response = self.safe_client.get_bytes(
            url,
            max_bytes=8 * 1024 * 1024,
            timeout=15,
            headers={"Accept": "application/xml,text/xml,*/*"},
        )
        return parse_xmltv(response.text, channel_id)

    def probe_live(
        self,
        owner: str,
        channels: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        return self.live_probe.probe(owner, channels)
