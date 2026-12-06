"""Discovery adapters for Douban, Bangumi and movie hot lists."""

from __future__ import annotations

import json
from decimal import Decimal, ROUND_HALF_UP
from time import monotonic
from typing import Any, Literal
from urllib.parse import urlencode

from app.life.watch.store import WatchStore


RecommendationSource = Literal["douban", "bangumi", "hot-list"]
HOT_LIST_IDS = {
    "douban_movie_weekly": ("movie", True),
    "douban_tv_chinese": ("tv_chinese", False),
    "douban_tv_global": ("tv_global", False),
    "douban_show_chinese": ("show_chinese", False),
    "douban_show_global": ("show_global", False),
    "baidu_teleplay": ("", False),
}


class RecommendationService:
    def __init__(
        self,
        store: WatchStore,
        client: Any,
        *,
        timeout: float = 10,
        cache_seconds: int = 60,
        hot_list_base: str = "https://60s.crystelf.top",
    ) -> None:
        self.store = store
        self.client = client
        self.timeout = timeout
        self.cache_seconds = cache_seconds
        self.hot_list_base = hot_list_base.rstrip("/")
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def _json(self, url: str, *, headers: dict[str, str] | None = None) -> Any:
        response = self.client.get_bytes(
            url,
            max_bytes=4 * 1024 * 1024,
            timeout=self.timeout,
            headers={
                "Accept": "application/json",
                "User-Agent": (
                    "NovaFlow Watch (+https://github.com/Cookie-yeah666/NovaFlow)"
                ),
                **(headers or {}),
            },
        )
        try:
            return json.loads(response.content)
        except (TypeError, ValueError) as exc:
            raise ValueError("推荐来源没有返回有效 JSON") from exc

    def _cached(self, key: str, loader):
        now = monotonic()
        hit = self._cache.get(key)
        if hit and now - hit[0] < self.cache_seconds:
            return hit[1]
        value = loader()
        self._cache[key] = (now, value)
        return value

    def douban(
        self,
        type_name: str,
        tag: str,
        page_start: int = 0,
        page_size: int = 20,
    ) -> dict[str, Any]:
        media_type = "tv" if type_name == "tv" else "movie"
        clean_tag = str(tag or "热门").strip()[:100]
        query = urlencode(
            {
                "type": media_type,
                "tag": clean_tag,
                "sort": "recommend",
                "page_limit": max(1, min(50, int(page_size))),
                "page_start": max(0, int(page_start)),
            }
        )
        url = f"https://movie.douban.com/j/search_subjects?{query}"

        def load():
            payload = self._json(
                url,
                headers={
                    "Referer": "https://movie.douban.com/",
                },
            )
            if not isinstance(payload, dict) or not isinstance(
                payload.get("subjects"), list
            ):
                raise ValueError("豆瓣推荐数据异常")
            items = []
            for raw in payload["subjects"]:
                if not isinstance(raw, dict):
                    continue
                item_id = str(raw.get("id") or "").strip()
                title = str(raw.get("title") or "").strip()
                cover = str(raw.get("cover") or "").strip()
                if not item_id or not title or not cover:
                    continue
                rating = str(raw.get("rate") or "").strip()
                items.append(
                    {
                        "id": item_id,
                        "title": title[:300],
                        "cover": cover[:1000],
                        "rating": rating if rating and rating != "0" else None,
                        "is_tv": media_type == "tv",
                    }
                )
            return {"source": "douban", "items": items}

        return self._cached(f"douban:{media_type}:{clean_tag}:{page_start}:{page_size}", load)

    @staticmethod
    def _weekday(value: Any) -> int | None:
        try:
            day = int(value)
        except (TypeError, ValueError):
            return None
        return day if 1 <= day <= 7 else None

    def bangumi(self) -> dict[str, Any]:
        def load():
            payload = self._json("https://api.bgm.tv/calendar")
            if not isinstance(payload, list):
                raise ValueError("Bangumi 放送表数据异常")
            days: list[dict[str, Any]] = []
            for raw_day in payload:
                if not isinstance(raw_day, dict):
                    continue
                weekday = self._weekday(
                    (raw_day.get("weekday") or {}).get("id")
                )
                if weekday is None:
                    continue
                items = []
                for raw in raw_day.get("items") or []:
                    if not isinstance(raw, dict):
                        continue
                    item_id = str(raw.get("id") or "").strip()
                    title = str(
                        raw.get("name_cn") or raw.get("name") or ""
                    ).strip()
                    images = raw.get("images") or {}
                    cover = str(
                        images.get("large")
                        or images.get("common")
                        or images.get("medium")
                        or ""
                    ).strip()
                    if not item_id or not title or not cover:
                        continue
                    score = (raw.get("rating") or {}).get("score") or 0
                    try:
                        score_value = float(score)
                    except (TypeError, ValueError):
                        score_value = 0
                    items.append(
                        {
                            "id": item_id,
                            "title": title[:300],
                            "cover": cover[:1000],
                            "rating": (
                                str(
                                    Decimal(str(score_value)).quantize(
                                        Decimal("0.1"),
                                        rounding=ROUND_HALF_UP,
                                    )
                                )
                                if score_value > 0
                                else None
                            ),
                            "is_tv": True,
                        }
                    )
                days.append(
                    {
                        "weekday": weekday,
                        "name": str(
                            (raw_day.get("weekday") or {}).get("cn") or ""
                        )[:40],
                        "items": items,
                    }
                )
            if not days:
                raise ValueError("Bangumi 放送表数据为空")
            days.sort(key=lambda day: day["weekday"])
            return {"source": "bangumi", "days": days}

        return self._cached("bangumi", load)

    def hot_list(self, list_id: str) -> dict[str, Any]:
        clean_id = str(list_id or "douban_movie_weekly")
        if clean_id not in HOT_LIST_IDS:
            raise ValueError("影视榜单无效")
        category, _is_movie = HOT_LIST_IDS[clean_id]
        path = (
            f"/v2/douban/weekly/{category}"
            if category
            else "/v2/baidu/teleplay"
        )

        def load():
            payload = self._json(f"{self.hot_list_base}{path}")
            if not isinstance(payload, dict) or not isinstance(
                payload.get("data"), list
            ):
                raise ValueError("影视榜单数据异常")
            items = []
            for index, raw in enumerate(payload["data"]):
                if not isinstance(raw, dict):
                    continue
                title = str(raw.get("title") or "").strip()
                cover = str(raw.get("cover") or raw.get("cover_proxy") or "").strip()
                if not title or not cover:
                    continue
                item_id = str(raw.get("id") or f"baidu_{index}")
                rating = raw.get("rating")
                items.append(
                    {
                        "id": item_id,
                        "title": title[:300],
                        "cover": cover[:1000],
                        "rating": (
                            str(rating)
                            if rating not in (None, "", 0, "0")
                            else None
                        ),
                        "is_tv": clean_id != "douban_movie_weekly",
                    }
                )
            if not items:
                raise ValueError("影视榜单数据为空")
            return {"source": "hot-list", "id": clean_id, "items": items}

        return self._cached(f"hot-list:{clean_id}", load)
