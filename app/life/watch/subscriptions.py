"""Import and synchronize LibreTV, TVBOX and source-catalog subscriptions."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from app.life.watch.store import WatchStore


MAX_SOURCES = 100
MAX_LIVE_SOURCES = 50
SPIDER_RE = re.compile(r"^csp_|\.(?:jar|js|py)(?:[?#].*)?$", re.IGNORECASE)
CMS_RE = re.compile(r"/api\.php/provide/vod", re.IGNORECASE)
SPIDER_EXT_RE = re.compile(r"\.(?:jar|js|py)(?:[?#].*)?$", re.IGNORECASE)
M3U_RE = re.compile(r"\.m3u8?(?:[?#].*)?$", re.IGNORECASE)
TXT_RE = re.compile(r"\.txt(?:[?#].*)?$", re.IGNORECASE)


def _normalize_url(value: Any, *, trim_slash: bool) -> str:
    raw = str(value or "").strip()
    if not raw or not re.match(r"^https?://", raw, re.IGNORECASE):
        return ""
    raw = raw.rstrip("#?")
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return ""
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return ""
    path = parsed.path.rstrip("/") if trim_slash else parsed.path
    return urlunsplit(
        (parsed.scheme, parsed.netloc, path, parsed.query, "")
    )


def _hostname(url: str) -> str:
    try:
        return urlsplit(url).hostname or url
    except ValueError:
        return url


def _name(value: Any, url: str) -> str:
    clean = str(value or "").strip()
    return (clean or _hostname(url))[:120]


@dataclass(slots=True)
class ParsedSubscription:
    format: str
    name: str = ""
    sources: list[dict[str, Any]] = field(default_factory=list)
    live_sources: list[dict[str, Any]] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)


class SourceSubscriptionParser:
    @staticmethod
    def _empty_stats(format_name: str) -> dict[str, Any]:
        return {
            "format": format_name,
            "skipped": 0,
            "skipped_by_reason": {},
            "skipped_samples": [],
            "truncated": 0,
        }

    @staticmethod
    def _skip(
        stats: dict[str, Any],
        reason: str,
        name: str = "",
    ) -> None:
        stats["skipped"] += 1
        by_reason = stats["skipped_by_reason"]
        by_reason[reason] = by_reason.get(reason, 0) + 1
        if name and len(stats["skipped_samples"]) < 3:
            if name not in stats["skipped_samples"]:
                stats["skipped_samples"].append(name)

    @classmethod
    def parse(cls, payload: Any) -> ParsedSubscription:
        if not isinstance(payload, (dict, list)):
            raise ValueError("订阅内容格式不正确")
        if isinstance(payload, dict) and (
            "sites" in payload or "lives" in payload
        ):
            return cls._parse_tvbox(payload)
        if isinstance(payload, list) and payload and all(
            isinstance(item, dict) and "baseUrl" in item for item in payload
        ):
            return cls._parse_catalog(payload)
        if isinstance(payload, list) and any(
            isinstance(item, dict) and "baseUrl" in item for item in payload
        ):
            raise ValueError("订阅内容混用了不同格式")
        return cls._parse_libretv(payload)

    @classmethod
    def _parse_libretv(cls, payload: Any) -> ParsedSubscription:
        if isinstance(payload, list):
            raw_sources = payload
            raw_live: list[Any] = []
            name = ""
        elif isinstance(payload, dict):
            raw_sources = payload.get("sources")
            raw_live = payload.get("liveSources")
            raw_sources = raw_sources if isinstance(raw_sources, list) else []
            raw_live = raw_live if isinstance(raw_live, list) else []
            name = str(payload.get("name") or "")[:120]
        else:
            raise ValueError("订阅内容格式不正确")
        if not raw_sources and not raw_live:
            raise ValueError("订阅内容格式不正确（缺少 sources / liveSources）")
        stats = cls._empty_stats("libretv")
        seen: set[str] = set()
        sources: list[dict[str, Any]] = []
        for raw in raw_sources:
            if not isinstance(raw, dict):
                cls._skip(stats, "invalid_url")
                continue
            url = _normalize_url(raw.get("url"), trim_slash=True)
            if not url:
                cls._skip(stats, "invalid_url", _name(raw.get("name"), ""))
                continue
            if url in seen:
                continue
            if len(sources) >= MAX_SOURCES:
                stats["truncated"] += 1
                continue
            seen.add(url)
            sources.append(
                {
                    "name": _name(raw.get("name"), url),
                    "url": url,
                    "detail": _normalize_url(
                        raw.get("detail"),
                        trim_slash=True,
                    ),
                    "is_adult": raw.get("isAdult") is True,
                }
            )
        live_sources: list[dict[str, Any]] = []
        seen_live: set[str] = set()
        for raw in raw_live:
            if not isinstance(raw, dict):
                cls._skip(stats, "invalid_url")
                continue
            url = _normalize_url(raw.get("url"), trim_slash=False)
            if not url:
                cls._skip(stats, "invalid_url", _name(raw.get("name"), ""))
                continue
            if not M3U_RE.search(url) or TXT_RE.search(url):
                cls._skip(stats, "non_m3u_live", _name(raw.get("name"), url))
                continue
            if url in seen_live:
                continue
            if len(live_sources) >= MAX_LIVE_SOURCES:
                stats["truncated"] += 1
                continue
            seen_live.add(url)
            live_sources.append(
                {
                    "name": _name(raw.get("name"), url),
                    "url": url,
                    "epg": _normalize_url(raw.get("epg"), trim_slash=False),
                }
            )
        return ParsedSubscription(
            format="libretv",
            name=name,
            sources=sources,
            live_sources=live_sources,
            stats=stats,
        )

    @classmethod
    def _parse_catalog(cls, payload: list[Any]) -> ParsedSubscription:
        stats = cls._empty_stats("source-catalog")
        sources: list[dict[str, Any]] = []
        seen: set[str] = set()
        for raw in payload:
            if not isinstance(raw, dict):
                cls._skip(stats, "invalid_url")
                continue
            if raw.get("enabled") is False:
                cls._skip(stats, "disabled", str(raw.get("name") or ""))
                continue
            url = _normalize_url(raw.get("baseUrl"), trim_slash=True)
            if not url:
                cls._skip(stats, "invalid_url", str(raw.get("name") or ""))
                continue
            if url in seen:
                continue
            if len(sources) >= MAX_SOURCES:
                stats["truncated"] += 1
                continue
            seen.add(url)
            sources.append({"name": _name(raw.get("name"), url), "url": url})
        if not sources:
            raise ValueError("接口目录没有可导入的源")
        return ParsedSubscription(
            format="source-catalog",
            sources=sources,
            stats=stats,
        )

    @classmethod
    def _parse_tvbox(cls, payload: dict[str, Any]) -> ParsedSubscription:
        stats = cls._empty_stats("tvbox")
        raw_sites = payload.get("sites") if isinstance(payload.get("sites"), list) else []
        raw_lives = payload.get("lives") if isinstance(payload.get("lives"), list) else []
        sources: list[dict[str, Any]] = []
        seen: set[str] = set()
        for raw in raw_sites:
            if not isinstance(raw, dict):
                cls._skip(stats, "invalid_url")
                continue
            name = str(raw.get("name") or "")
            api = str(raw.get("api") or "").strip()
            raw_type = raw.get("type")
            try:
                site_type = int(raw_type) if raw_type is not None else None
            except (TypeError, ValueError):
                site_type = None
            if site_type == 3 or SPIDER_RE.search(api) or api.startswith(("./", "../")):
                cls._skip(stats, "spider", name)
                continue
            if str(raw.get("searchable")) == "0":
                cls._skip(stats, "unsearchable", name)
                continue
            if site_type == 0 and not CMS_RE.search(api):
                cls._skip(stats, "xml", name)
                continue
            if site_type not in (None, 1, 4) and not CMS_RE.search(api):
                cls._skip(stats, "xml", name)
                continue
            url = _normalize_url(api, trim_slash=True)
            if not url:
                cls._skip(stats, "invalid_url", name)
                continue
            if url in seen:
                continue
            if len(sources) >= MAX_SOURCES:
                stats["truncated"] += 1
                continue
            seen.add(url)
            sources.append({"name": _name(name, url), "url": url})
        live_sources: list[dict[str, Any]] = []
        seen_live: set[str] = set()
        for raw in raw_lives:
            if not isinstance(raw, dict):
                cls._skip(stats, "invalid_url")
                continue
            name = str(raw.get("name") or "")
            url = _normalize_url(raw.get("url"), trim_slash=False)
            if not url:
                cls._skip(stats, "invalid_url", name)
                continue
            try:
                live_type = (
                    int(raw.get("type"))
                    if raw.get("type") is not None
                    else 0
                )
            except (TypeError, ValueError):
                live_type = 0
            if live_type != 0 or not M3U_RE.search(url) or TXT_RE.search(url):
                cls._skip(stats, "non_m3u_live", name)
                continue
            if url in seen_live:
                continue
            if len(live_sources) >= MAX_LIVE_SOURCES:
                stats["truncated"] += 1
                continue
            seen_live.add(url)
            live_sources.append(
                {
                    "name": _name(name, url),
                    "url": url,
                    "epg": _normalize_url(raw.get("epg"), trim_slash=False),
                }
            )
        if not sources and not live_sources:
            raise ValueError("TVBOX 配置没有可直接导入的源")
        return ParsedSubscription(
            format="tvbox",
            name=str(payload.get("name") or "")[:120],
            sources=sources,
            live_sources=live_sources,
            stats=stats,
        )


class SourceSubscriptionService:
    def __init__(self, store: WatchStore, client: Any) -> None:
        self.store = store
        self.client = client

    def list(self, owner: str) -> list[dict[str, Any]]:
        return self.store.subscriptions.list(owner)

    def add(
        self,
        owner: str,
        url: str,
        *,
        name: str = "",
        refresh_days: int | None = None,
    ) -> dict[str, Any]:
        return self.store.subscriptions.create(
            owner,
            url=url,
            name=name,
            refresh_days=refresh_days,
        )

    def update(
        self,
        owner: str,
        subscription_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        return self.store.subscriptions.update(
            owner,
            subscription_id,
            payload,
        )

    def delete(self, owner: str, subscription_id: str) -> bool:
        return self.store.subscriptions.delete(owner, subscription_id)

    def sync(self, owner: str, subscription_id: str) -> dict[str, Any]:
        subscription = self.store.subscriptions.get(owner, subscription_id)
        if subscription is None:
            raise LookupError("订阅不存在")
        if not subscription["enabled"]:
            return {
                "format": subscription["format"],
                "imported_sources": 0,
                "imported_live_sources": 0,
                "stats": {},
            }
        response = self.client.get_bytes(
            subscription["url"],
            max_bytes=8 * 1024 * 1024,
            timeout=15,
            headers={"Accept": "application/json"},
        )
        stripped = response.content.lstrip()
        if stripped.startswith(b"<"):
            error = "订阅地址返回了 HTML，不是 JSON"
            self.store.subscriptions.mark_sync(
                owner,
                subscription_id,
                format_name=subscription["format"],
                counts={"sources": 0, "live": 0},
                error=error,
            )
            raise ValueError(error)
        try:
            payload = json.loads(response.content)
        except (TypeError, ValueError) as exc:
            error = "订阅内容不是合法的 JSON"
            self.store.subscriptions.mark_sync(
                owner,
                subscription_id,
                format_name=subscription["format"],
                counts={"sources": 0, "live": 0},
                error=error,
            )
            raise ValueError(error) from exc
        parsed = SourceSubscriptionParser.parse(payload)

        self.store.sources.delete_imported(owner, subscription_id)
        self.store.live_sources.delete_imported(owner, subscription_id)
        imported_sources = 0
        for index, source in enumerate(parsed.sources):
            self.store.sources.create(
                owner,
                {
                    "id": f"{subscription_id}-vod-{index}",
                    "name": source["name"],
                    "api_url": source["url"],
                    "detail_url": source.get("detail") or "",
                    "adult": source.get("is_adult", False),
                    "subscription_id": subscription_id,
                },
            )
            imported_sources += 1
        imported_live = 0
        for index, source in enumerate(parsed.live_sources):
            self.store.live_sources.create(
                owner,
                url=source["url"],
                name=source["name"],
                epg=source.get("epg") or "",
                subscription_id=subscription_id,
                source_id=f"{subscription_id}-live-{index}",
            )
            imported_live += 1
        counts = {"sources": imported_sources, "live": imported_live}
        self.store.subscriptions.mark_sync(
            owner,
            subscription_id,
            format_name=parsed.format,
            counts=counts,
        )
        return {
            "format": parsed.format,
            "name": parsed.name,
            "imported_sources": imported_sources,
            "imported_live_sources": imported_live,
            "stats": parsed.stats,
        }

    def export(self, owner: str) -> dict[str, Any]:
        return {
            "name": "NovaFlow Watch Sources",
            "version": 2,
            "sources": [
                {
                    "name": source.name,
                    "url": source.api_url,
                    "detail": source.detail_url,
                    "isAdult": source.adult,
                }
                for source in self.store.sources.list(owner)
            ],
            "liveSources": [
                {
                    "name": source["name"],
                    "url": source["m3u_url"],
                    "epg": source["epg_url"],
                }
                for source in self.store.live_sources.list(owner)
            ],
        }
