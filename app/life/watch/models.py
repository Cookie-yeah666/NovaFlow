"""Normalized domain types for the native NovaFlow watch workspace."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


RecommendationSource = Literal["douban", "bangumi", "hot-list"]
ImageProxyMode = Literal["direct", "proxy", "custom"]


@dataclass(slots=True)
class WatchPreferences:
    autoplay_next: bool = True
    adult_filter: bool = True
    ad_filter: bool = True
    recommendation_source: RecommendationSource = "hot-list"
    recommendation_source_touched: bool = False
    douban_categories: list[dict[str, Any]] = field(default_factory=list)
    subscription_urls: list[str] = field(default_factory=list)
    volume_boost: bool = False
    mini_progress_bar: bool = True
    auto_skip_segments: bool = True
    image_proxy_mode: ImageProxyMode = "direct"
    image_proxy_mode_touched: bool = False
    custom_image_proxy: str = ""
    updated_at: str = ""


@dataclass(frozen=True, slots=True)
class WatchSource:
    id: str
    name: str
    api_url: str
    detail_url: str = ""
    adult: bool = False
    selected: bool = True
    enabled: bool = True
    position: int = 0
    subscription_id: str = ""
    created_at: str = ""
    updated_at: str = ""


@dataclass(frozen=True, slots=True)
class SearchResult:
    source_id: str
    source_name: str
    vod_id: str
    name: str
    pic: str = ""
    type_name: str = ""
    year: str = ""
    region: str = ""
    remarks: str = ""
    source_url: str = ""
    adult: bool = False


@dataclass(frozen=True, slots=True)
class Episode:
    name: str
    url: str
    route: str = ""


@dataclass(frozen=True, slots=True)
class VideoDetail:
    episodes: list[Episode]
    video_info: dict[str, Any]


@dataclass(frozen=True, slots=True)
class SourceHealth:
    source_id: str
    ok: bool
    latency_ms: int | None
    error: str
    fail_streak: int
    disable_count: int
    disabled_until: str | None
    permanent: bool
    manual_disabled: bool
    checked_at: str


@dataclass(frozen=True, slots=True)
class SearchFailure:
    source_id: str
    source_name: str
    error: str
    timed_out: bool = False


@dataclass(frozen=True, slots=True)
class SearchPage:
    query: str
    results: list[SearchResult]
    failures: list[SearchFailure]
    searched_sources: int


@dataclass(frozen=True, slots=True)
class ProbeItem:
    source_id: str
    vod_id: str
    episode_index: int = 0


@dataclass(frozen=True, slots=True)
class QualityResult:
    source_id: str
    vod_id: str
    episode_index: int
    url: str
    height: int | None
    error: str
    cached: bool = False


class WatchSourceError(ValueError):
    """Raised when a movie source returns unusable data."""
