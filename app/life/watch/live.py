"""Native live-channel probing with cached health results."""

from __future__ import annotations

import hashlib
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from time import monotonic
from typing import Any
from urllib.parse import urljoin
from xml.etree import ElementTree

from app.life.watch.store import WatchStore


CODECS_RE = re.compile(r'CODECS="([^"]+)"', re.IGNORECASE)
ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')


def parse_live_playlist(content: str, source_url: str) -> dict[str, Any]:
    channels: list[dict[str, Any]] = []
    pending: dict[str, Any] | None = None
    playlist_name = ""
    for raw in str(content or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if line.startswith("#PLAYLIST:"):
            playlist_name = line.split(":", 1)[1].strip()
            continue
        if line.startswith("#EXTINF:"):
            label = line.rsplit(",", 1)[-1].strip()
            attrs = dict(ATTR_RE.findall(line))
            pending = {
                "name": attrs.get("tvg-name") or label or "未命名频道",
                "raw_name": attrs.get("tvg-name") or label,
                "tvg_id": attrs.get("tvg-id", ""),
                "logo": urljoin(source_url, attrs.get("tvg-logo", ""))
                if attrs.get("tvg-logo")
                else "",
                "group": attrs.get("group-title", ""),
            }
            continue
        if line.startswith("#EXTGRP:") and pending is not None:
            pending["group"] = line.split(":", 1)[1].strip()
            continue
        if line and not line.startswith("#") and pending is not None:
            absolute = urljoin(source_url, line)
            if not absolute.startswith(("http://", "https://")):
                pending = None
                continue
            channel_id = pending.get("tvg_id") or hashlib.sha1(
                absolute.encode("utf-8")
            ).hexdigest()[:12]
            channels.append(
                {
                    "id": channel_id,
                    "name": pending["name"],
                    "rawName": pending.get("raw_name", ""),
                    "url": absolute,
                    "logo": pending.get("logo", ""),
                    "group": pending.get("group", ""),
                    "tvgId": pending.get("tvg_id", ""),
                }
            )
            pending = None
    channels = [item for item in channels if item["url"].startswith(("http://", "https://"))]
    groups = sorted({item["group"] for item in channels if item["group"]})
    return {
        "name": playlist_name,
        "channels": channels,
        "groups": groups,
    }


def _xmltv_time(value: str) -> int:
    match = re.match(r"(\d{14})\s*([+-]\d{4})?", value.strip())
    if not match:
        return 0
    parsed = datetime.strptime(
        match.group(1) + " " + (match.group(2) or "+0000"),
        "%Y%m%d%H%M%S %z",
    )
    return int(parsed.timestamp())


def parse_xmltv(
    content: str,
    channel_id: str,
    *,
    now: int | None = None,
) -> dict[str, Any]:
    root = ElementTree.fromstring(content)
    current_time = int(now or datetime.now().timestamp())
    programs: list[dict[str, Any]] = []
    for node in root.findall("programme"):
        if node.attrib.get("channel") != channel_id:
            continue
        title = node.findtext("title", default="").strip()
        desc = node.findtext("desc", default="").strip()
        start = _xmltv_time(node.attrib.get("start", ""))
        stop = _xmltv_time(node.attrib.get("stop", ""))
        duration = max(0, stop - start)
        elapsed = max(0, min(duration, current_time - start))
        programs.append(
            {
                "channelId": channel_id,
                "start": start,
                "stop": stop,
                "title": title,
                "desc": desc,
                "isCurrent": bool(
                    duration and start <= current_time < stop
                ),
                "isPast": bool(duration and stop <= current_time),
                "progress": (
                    round(elapsed / duration, 4) if duration else 0
                ),
            }
        )
    programs.sort(key=lambda item: item["start"])
    current = next(
        (
            item
            for item in programs
            if item["start"] <= current_time < item["stop"]
        ),
        None,
    )
    next_program = next(
        (item for item in programs if item["start"] > current_time),
        None,
    )
    return {
        "channelId": channel_id,
        "current": current,
        "next": next_program,
        "programs": programs,
    }


class LiveProbe:
    def __init__(
        self,
        store: WatchStore,
        client: Any,
        *,
        ttl_seconds: int = 6 * 60 * 60,
        timeout: float = 10,
    ) -> None:
        self.store = store
        self.client = client
        self.ttl_seconds = ttl_seconds
        self.timeout = timeout

    def _probe_one(self, owner: str, channel: dict[str, Any]) -> dict[str, Any]:
        url = str(channel.get("url") or "").strip()
        cache_key = hashlib.sha256(url.encode("utf-8")).hexdigest()
        cached = self.store.get_probe_cache(owner, "live", cache_key)
        if cached is not None:
            return {**cached, "id": channel.get("id", ""), "cached": True}
        started = monotonic()
        ok = True
        error = ""
        level = "head"
        codec = ""
        kbps: int | None = None
        try:
            response = self.client.get_bytes(
                url,
                max_bytes=2 * 1024 * 1024,
                timeout=self.timeout,
                headers={
                    "Accept": (
                        "application/vnd.apple.mpegurl,"
                        "application/x-mpegURL,video/x-flv,*/*;q=0.8"
                    ),
                    "Range": "bytes=0-262143",
                },
            )
            content_type = response.headers.get("content-type", "").lower()
            content = response.content
            if "text/html" in content_type or content.lstrip().startswith(
                b"<html"
            ):
                ok = False
                error = "来源返回了 HTML"
            elif b"#EXTM3U" in content[:4096]:
                level = "manifest"
                match = CODECS_RE.search(
                    content[:200_000].decode("utf-8", errors="ignore")
                )
                codec = match.group(1) if match else ""
                bandwidth_match = re.search(
                    rb"BANDWIDTH=(\d+)",
                    content[:200_000],
                )
                if bandwidth_match:
                    kbps = max(1, int(bandwidth_match.group(1)) // 1000)
            elif content.startswith(b"FLV"):
                level = "head"
            elif not content_type.startswith(
                ("video/", "application/octet-stream")
            ):
                ok = False
                error = f"不支持的内容类型：{content_type or 'unknown'}"
        except Exception as exc:  # noqa: BLE001
            ok = False
            error = str(exc)[:300] or type(exc).__name__
        latency_ms = max(0, round((monotonic() - started) * 1000))
        result = {
            "id": str(channel.get("id") or ""),
            "ok": ok,
            "latency_ms": latency_ms,
            "level": level,
            "codec": codec,
            "kbps": kbps,
            "timed_out": "timeout" in error.lower(),
            "error": error,
            "cached": False,
        }
        self.store.set_probe_cache(
            owner,
            "live",
            cache_key,
            result,
            ttl_seconds=self.ttl_seconds,
        )
        return result

    def probe(
        self,
        owner: str,
        channels: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if not channels:
            return []
        with ThreadPoolExecutor(max_workers=min(6, len(channels))) as pool:
            return list(
                pool.map(
                    lambda channel: self._probe_one(owner, channel),
                    channels,
                )
            )
