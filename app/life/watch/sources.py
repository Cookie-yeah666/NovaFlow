"""Normalizers for user-configured Apple CMS movie sources."""

from __future__ import annotations

import html as html_module
import json
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any
from urllib.parse import (
    parse_qsl,
    urlencode,
    urljoin,
    urlsplit,
    urlunsplit,
)

from app.life.watch.models import (
    Episode,
    SearchResult,
    VideoDetail,
    WatchSource,
    WatchSourceError,
)


DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/html;q=0.9,*/*;q=0.8",
}

M3U8_PATTERN = re.compile(r"https?://[^\"'\s<>]+?\.m3u8(?:\?[^\"'\s<>]*)?")
ADULT_KEYWORDS = (
    "伦理片",
    "福利",
    "日本伦理",
    "擦边",
    "韩国伦理",
    "里番动漫",
    "门事件",
    "萝莉少女",
    "制服诱惑",
    "国产传媒",
    "cosplay",
    "黑丝诱惑",
    "无码",
    "有码",
    "swag",
    "网红主播",
    "色情片",
    "福利视频",
    "自拍偷拍",
)

_CN_DIGITS = {
    "零": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


def _text(value: Any, limit: int = 10_000) -> str:
    if not isinstance(value, (str, int, float)):
        return ""
    return str(value).strip()[:limit]


def normalize_title(value: str) -> str:
    text = str(value or "").lower().strip()
    return "".join(
        character
        for character in text
        if not unicodedata.category(character).startswith(("P", "S", "Z"))
        and not character.isspace()
    )


def _chinese_number(value: str) -> int | None:
    if value.isdigit():
        return int(value)
    if value in _CN_DIGITS:
        return _CN_DIGITS[value]
    if "十" in value:
        tens, _, units = value.partition("十")
        if len(tens) > 1 or len(units) > 1:
            return None
        tens_value = _CN_DIGITS.get(tens, 1) if tens else 1
        units_value = _CN_DIGITS.get(units, 0) if units else 0
        return tens_value * 10 + units_value
    return None


def _season(
    value: str,
    *,
    allow_annotations: bool = False,
    query_side: bool = False,
) -> tuple[str, int] | None:
    text = str(value or "").strip()
    explicit = re.match(
        r"^(.*?)\s*第\s*([0-9]+|[一二两三四五六七八九十]{1,3})\s*季"
        + (r".*$" if allow_annotations else r"$"),
        text,
    )
    if explicit:
        season = _chinese_number(explicit.group(2))
        if season is not None and normalize_title(explicit.group(1)):
            return normalize_title(explicit.group(1)), season
    bare_pattern = (
        r"^(.*?)\s*([0-9]+)$"
        if query_side
        else r"^(.*?)\s+([0-9]+)$"
    )
    bare = re.match(bare_pattern, text)
    if bare:
        season = _chinese_number(bare.group(2))
        if season is not None and normalize_title(bare.group(1)):
            return normalize_title(bare.group(1)), season
    return None


def is_relevant(query: str, title: str) -> bool:
    normalized_query = normalize_title(query)
    normalized_title = normalize_title(title)
    if not normalized_query or not normalized_title:
        return False
    if normalized_query == normalized_title:
        return True

    query_season = _season(query, query_side=True)
    title_season = _season(
        title,
        allow_annotations=True,
    )
    if query_season:
        title_without_space = _season(
            title,
            allow_annotations=True,
            query_side=True,
        )
        return query_season == (title_season or title_without_space)

    if normalized_query in normalized_title:
        return True
    tokens = [
        normalize_title(token)
        for token in str(query or "").split()
        if normalize_title(token)
    ]
    return len(tokens) > 1 and all(token in normalized_title for token in tokens)


def is_adult_content(type_name: str | None) -> bool:
    value = str(type_name or "").casefold()
    return any(keyword.casefold() in value for keyword in ADULT_KEYWORDS)


def parse_search_payload(
    payload: Any,
    source: WatchSource,
) -> list[SearchResult]:
    if not isinstance(payload, dict):
        raise WatchSourceError("API 返回的数据格式无效")
    items = payload.get("list")
    if items is not None and not isinstance(items, list):
        raise WatchSourceError("API 返回的数据格式无效")
    results: list[SearchResult] = []
    seen: set[tuple[str, str]] = set()
    for raw in items or []:
        if not isinstance(raw, dict):
            continue
        vod_id = _text(raw.get("vod_id"), 120)
        name = _text(raw.get("vod_name"), 300)
        if not vod_id or not name:
            continue
        key = (vod_id, normalize_title(name))
        if key in seen:
            continue
        seen.add(key)
        results.append(
            SearchResult(
                source_id=source.id,
                source_name=source.name,
                vod_id=vod_id,
                name=name,
                pic=_text(raw.get("vod_pic"), 1000),
                type_name=_text(raw.get("type_name"), 120),
                year=_text(raw.get("vod_year"), 20),
                region=_text(raw.get("vod_area"), 80),
                remarks=_text(raw.get("vod_remarks"), 200),
                source_url=source.api_url,
                adult=source.adult,
            )
        )
    return results


def parse_play_url(raw: str) -> list[Episode]:
    if not raw:
        return []
    groups: list[tuple[str, list[Episode]]] = []
    for group in str(raw).split("$$$"):
        route, _, body = group.partition("$")
        if not body:
            route, body = "", group
        episodes: list[Episode] = []
        for index, entry in enumerate(body.split("#"), start=1):
            name, separator, url = entry.partition("$")
            if not separator:
                name, url = f"第{index}集", entry
            clean_url = url.strip().rstrip(",)")
            if clean_url.startswith(("http://", "https://")):
                episodes.append(
                    Episode(
                        name=name.strip() or f"第{index}集",
                        url=clean_url,
                        route=route.strip(),
                    )
                )
        if episodes:
            groups.append((route, episodes))
    if not groups:
        return []
    for _route, episodes in groups:
        if any(".m3u8" in episode.url for episode in episodes):
            return episodes
    return groups[0][1]


def extract_m3u8_from_text(value: str) -> list[Episode]:
    episodes: list[Episode] = []
    seen: set[str] = set()
    for index, match in enumerate(M3U8_PATTERN.findall(value or ""), start=1):
        url = match.rstrip("),")
        if url in seen:
            continue
        seen.add(url)
        episodes.append(Episode(f"第{index}集", url))
    return episodes


def parse_detail_payload(
    payload: Any,
    source: WatchSource,
) -> VideoDetail:
    if not isinstance(payload, dict):
        raise WatchSourceError("详情数据格式无效")
    items = payload.get("list")
    if not isinstance(items, list) or not items or not isinstance(items[0], dict):
        raise WatchSourceError("详情内容无效")
    raw = items[0]
    title = _text(raw.get("vod_name"), 300)
    if not title:
        raise WatchSourceError("详情缺少影片标题")
    episodes = parse_play_url(_text(raw.get("vod_play_url"), 2_000_000))
    if not episodes:
        episodes = extract_m3u8_from_text(
            _text(raw.get("vod_content"), 2_000_000)
        )
    video_info = {
        "title": title,
        "cover": _text(raw.get("vod_pic"), 1000),
        "description": _text(raw.get("vod_content"), 30_000),
        "desc": _text(raw.get("vod_content"), 30_000),
        "type_name": _text(raw.get("type_name"), 120),
        "year": _text(raw.get("vod_year"), 20),
        "region": _text(raw.get("vod_area"), 80),
        "director": _text(raw.get("vod_director"), 500),
        "actor": _text(raw.get("vod_actor"), 3000),
        "remarks": _text(raw.get("vod_remarks"), 200),
        "source_id": source.id,
        "source_name": source.name,
        "source_url": source.api_url,
    }
    return VideoDetail(episodes=episodes, video_info=video_info)


def _strip_html(value: str) -> str:
    return re.sub(r"<[^>]+>", " ", html_module.unescape(value)).strip()


def parse_detail_page_html(
    content: str,
    source: WatchSource,
) -> VideoDetail:
    episodes = extract_m3u8_from_text(content)
    title_match = re.search(
        r"<h1[^>]*>(.*?)</h1>",
        content,
        flags=re.IGNORECASE | re.DOTALL,
    )
    desc_match = re.search(
        r"<div[^>]*class=[\"'][^\"']*sketch[^\"']*[\"'][^>]*>(.*?)</div>",
        content,
        flags=re.IGNORECASE | re.DOTALL,
    )
    return VideoDetail(
        episodes=episodes,
        video_info={
            "title": _strip_html(title_match.group(1)) if title_match else "",
            "description": _strip_html(desc_match.group(1)) if desc_match else "",
            "desc": _strip_html(desc_match.group(1)) if desc_match else "",
            "source_id": source.id,
            "source_name": source.name,
            "source_url": source.api_url,
        },
    )


def parse_m3u(
    content: str,
    base_url: str = "",
    *,
    name: str = "",
) -> dict[str, Any]:
    channels: list[dict[str, Any]] = []
    groups: list[str] = []
    pending: dict[str, str] | None = None
    pending_group = ""
    seen: set[str] = set()
    for raw_line in str(content or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#EXTINF"):
            attrs = {
                key.lower(): value
                for key, value in re.findall(r'([\w-]+)="([^"]*)"', line)
            }
            title = line.rsplit(",", 1)[-1].strip() if "," in line else ""
            pending = attrs
            pending_group = attrs.get("group-title", "")
            pending["_title"] = title
            continue
        if line.startswith("#EXTGRP"):
            pending_group = line.partition(":")[2].strip()
            continue
        if line.startswith("#"):
            continue
        url = urljoin(base_url, line)
        if urlsplit(url).scheme not in {"http", "https"}:
            pending = None
            pending_group = ""
            continue
        if url in seen:
            pending = None
            pending_group = ""
            continue
        attrs = pending or {}
        channel_name = attrs.get("tvg-name") or attrs.get("_title") or url
        group = pending_group or "未分组"
        logo = attrs.get("tvg-logo", "")
        if logo:
            logo = urljoin(base_url, logo)
        channel_id = attrs.get("tvg-id") or hashlib_short(url)
        channels.append(
            {
                "id": channel_id,
                "name": channel_name[:120],
                "url": url,
                "logo": logo,
                "group": group[:120],
                "tvg_id": attrs.get("tvg-id", ""),
                "raw_name": attrs.get("tvg-name", ""),
            }
        )
        if group not in groups:
            groups.append(group)
        seen.add(url)
        pending = None
        pending_group = ""
    return {"name": name, "channels": channels, "groups": groups}


def hashlib_short(value: str, length: int = 12) -> str:
    import hashlib

    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:length]


def _xmltv_time(value: str) -> datetime | None:
    raw = str(value or "").strip()
    for fmt in ("%Y%m%d%H%M%S %z", "%Y%m%d%H%M%S"):
        try:
            parsed = datetime.strptime(raw, fmt)
        except ValueError:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    return None


def parse_xmltv(
    content: str,
    channel_id: str,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise ValueError("EPG 节目单无法解析") from exc
    current_time = now or datetime.now(timezone.utc)
    programs: list[dict[str, Any]] = []
    for node in root.findall(".//programme"):
        if node.get("channel") != channel_id:
            continue
        start = _xmltv_time(node.get("start", ""))
        stop = _xmltv_time(node.get("stop", ""))
        title = _text(node.findtext("title"), 300)
        if start is None or stop is None or stop <= start or not title:
            continue
        desc = _text(node.findtext("desc"), 3000)
        programs.append(
            {
                "channel_id": channel_id,
                "start": start.isoformat(timespec="seconds"),
                "stop": stop.isoformat(timespec="seconds"),
                "title": title,
                "desc": desc,
            }
        )
    programs.sort(key=lambda item: item["start"])
    current = None
    next_program = None
    for program in programs:
        start = datetime.fromisoformat(program["start"])
        stop = datetime.fromisoformat(program["stop"])
        if start <= current_time < stop:
            current = {
                **program,
                "progress": round(
                    (current_time - start).total_seconds()
                    / (stop - start).total_seconds()
                    * 100
                ),
            }
        elif start >= current_time and next_program is None:
            next_program = program
    return {
        "channel_id": channel_id,
        "current": current,
        "next": next_program,
        "programs": programs,
    }


def _cms_url(base: str, params: dict[str, str]) -> str:
    parsed = urlsplit(base)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query.update(params)
    return urlunsplit(
        (
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            urlencode(query),
            "",
        )
    )


class CmsSourceAdapter:
    """Small adapter over an injected `SafeHttpClient`-compatible object."""

    def __init__(
        self,
        client: Any,
        *,
        timeout: float = 15,
        max_bytes: int = 4 * 1024 * 1024,
    ) -> None:
        self.client = client
        self.timeout = timeout
        self.max_bytes = max_bytes

    def _json(self, url: str) -> Any:
        response = self.client.get_bytes(
            url,
            max_bytes=self.max_bytes,
            timeout=self.timeout,
            headers=DEFAULT_HEADERS,
        )
        content_type = response.headers.get("content-type", "")
        if "json" not in content_type.lower():
            stripped = response.content.lstrip()
            if not stripped.startswith((b"{", b"[")):
                raise WatchSourceError("来源没有返回 JSON")
        try:
            return json.loads(response.content)
        except (TypeError, ValueError) as exc:
            raise WatchSourceError("来源 JSON 无法解析") from exc

    def search(
        self,
        source: WatchSource,
        query: str,
        limit: int,
        max_pages: int = 5,
    ) -> list[SearchResult]:
        clean_query = str(query or "").strip()
        if not clean_query:
            return []
        results: list[SearchResult] = []
        seen: set[tuple[str, str]] = set()
        page_count = 1
        page = 1
        while page <= max(1, min(50, int(max_pages))):
            url = _cms_url(
                source.api_url,
                {
                    "ac": "detail",
                    "wd": clean_query,
                    "pg": str(page),
                },
            )
            payload = self._json(url)
            if page == 1 and isinstance(payload, dict):
                try:
                    page_count = max(1, int(payload.get("pagecount") or 1))
                except (TypeError, ValueError):
                    page_count = 1
            for item in parse_search_payload(payload, source):
                key = (item.vod_id, normalize_title(item.name))
                if key in seen:
                    continue
                seen.add(key)
                results.append(item)
                if len(results) >= max(0, int(limit)):
                    return results
            if page >= page_count:
                break
            page += 1
        return results[: max(0, int(limit))]

    def detail(self, source: WatchSource, vod_id: str) -> VideoDetail:
        clean_id = str(vod_id or "").strip()
        if not clean_id:
            raise WatchSourceError("影片 ID 不能为空")
        url = _cms_url(
            source.api_url,
            {"ac": "detail", "ids": clean_id},
        )
        detail = parse_detail_payload(self._json(url), source)
        if detail.episodes or not source.detail_url:
            return detail
        detail_url = f"{source.detail_url.rstrip('/')}/{clean_id}.html"
        response = self.client.get_bytes(
            detail_url,
            max_bytes=self.max_bytes,
            timeout=self.timeout,
            headers=DEFAULT_HEADERS,
        )
        return parse_detail_page_html(response.text, source)
