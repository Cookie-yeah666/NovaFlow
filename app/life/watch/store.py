"""Owner-scoped persistence for the native NovaFlow watch workspace."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlsplit
from uuid import uuid4

from app.life.watch.models import SourceHealth, WatchPreferences, WatchSource
from app.life.watch.safety import validate_public_url


SCHEMA = """
CREATE TABLE IF NOT EXISTS life_watch_sources (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    name TEXT NOT NULL,
    api_url TEXT NOT NULL,
    detail_url TEXT NOT NULL DEFAULT '',
    source_kind TEXT NOT NULL DEFAULT 'apple-cms',
    selected INTEGER NOT NULL DEFAULT 1,
    adult INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    position INTEGER NOT NULL DEFAULT 0,
    subscription_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(owner_id, api_url, source_kind)
);
CREATE INDEX IF NOT EXISTS ix_life_watch_sources_owner
    ON life_watch_sources(owner_id, position, updated_at);

CREATE TABLE IF NOT EXISTS life_watch_health (
    owner_id TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES life_watch_sources(id) ON DELETE CASCADE,
    ok INTEGER NOT NULL DEFAULT 0,
    latency_ms INTEGER,
    error TEXT NOT NULL DEFAULT '',
    fail_streak INTEGER NOT NULL DEFAULT 0,
    disable_count INTEGER NOT NULL DEFAULT 0,
    disabled_until TEXT,
    permanent INTEGER NOT NULL DEFAULT 0,
    manual_disabled INTEGER NOT NULL DEFAULT 0,
    checked_at TEXT NOT NULL,
    PRIMARY KEY(owner_id, source_id)
);

CREATE TABLE IF NOT EXISTS life_watch_subscriptions (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    url TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    format TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    refresh_days INTEGER,
    fail_streak INTEGER NOT NULL DEFAULT 0,
    last_sync_at TEXT,
    last_status TEXT NOT NULL DEFAULT '',
    last_error TEXT NOT NULL DEFAULT '',
    last_counts_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(owner_id, url)
);

CREATE TABLE IF NOT EXISTS life_watch_favorites (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    legacy_show_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    cover TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    type_name TEXT NOT NULL DEFAULT '',
    year TEXT NOT NULL DEFAULT '',
    region TEXT NOT NULL DEFAULT '',
    remarks TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'want',
    source_id TEXT NOT NULL DEFAULT '',
    vod_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_life_watch_favorites_legacy
    ON life_watch_favorites(owner_id, legacy_show_id)
    WHERE legacy_show_id != '';
CREATE INDEX IF NOT EXISTS ix_life_watch_favorites_owner
    ON life_watch_favorites(owner_id, updated_at);

CREATE TABLE IF NOT EXISTS life_watch_progress (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    favorite_id TEXT NOT NULL DEFAULT '',
    legacy_show_id TEXT NOT NULL DEFAULT '',
    source_id TEXT NOT NULL DEFAULT '',
    vod_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    episode_index INTEGER NOT NULL DEFAULT 0,
    position_seconds REAL NOT NULL DEFAULT 0,
    duration_seconds REAL NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_life_watch_progress_owner
    ON life_watch_progress(owner_id, updated_at);
CREATE INDEX IF NOT EXISTS ix_life_watch_progress_target
    ON life_watch_progress(owner_id, source_id, vod_id, episode_index);

CREATE TABLE IF NOT EXISTS life_watch_history (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    favorite_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    source_id TEXT NOT NULL DEFAULT '',
    vod_id TEXT NOT NULL DEFAULT '',
    episode_index INTEGER NOT NULL DEFAULT 0,
    position_seconds REAL NOT NULL DEFAULT 0,
    duration_seconds REAL NOT NULL DEFAULT 0,
    watched_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_life_watch_history_owner
    ON life_watch_history(owner_id, watched_at DESC);

CREATE TABLE IF NOT EXISTS life_watch_live_sources (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    m3u_url TEXT NOT NULL,
    epg_url TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    selected INTEGER NOT NULL DEFAULT 1,
    subscription_id TEXT NOT NULL DEFAULT '',
    last_sync_at TEXT,
    last_status TEXT NOT NULL DEFAULT '',
    last_error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(owner_id, m3u_url)
);

CREATE TABLE IF NOT EXISTS life_watch_live_favorites (
    owner_id TEXT NOT NULL,
    channel_url TEXT NOT NULL,
    channel_id TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    logo TEXT NOT NULL DEFAULT '',
    group_name TEXT NOT NULL DEFAULT '',
    tvg_id TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    PRIMARY KEY(owner_id, channel_url)
);

CREATE TABLE IF NOT EXISTS life_watch_live_recent (
    owner_id TEXT NOT NULL,
    channel_url TEXT NOT NULL,
    channel_id TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    logo TEXT NOT NULL DEFAULT '',
    group_name TEXT NOT NULL DEFAULT '',
    tvg_id TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    watched_at TEXT NOT NULL,
    PRIMARY KEY(owner_id, channel_url)
);

CREATE TABLE IF NOT EXISTS life_watch_probe_cache (
    owner_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    cache_key TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(owner_id, kind, cache_key)
);

CREATE TABLE IF NOT EXISTS life_watch_settings (
    owner_id TEXT PRIMARY KEY,
    autoplay_next INTEGER NOT NULL DEFAULT 1,
    adult_filter INTEGER NOT NULL DEFAULT 1,
    ad_filter INTEGER NOT NULL DEFAULT 1,
    recommendation_source TEXT NOT NULL DEFAULT 'hot-list',
    recommendation_source_touched INTEGER NOT NULL DEFAULT 0,
    douban_categories_json TEXT NOT NULL DEFAULT '[]',
    volume_boost INTEGER NOT NULL DEFAULT 0,
    mini_progress_bar INTEGER NOT NULL DEFAULT 1,
    auto_skip_segments INTEGER NOT NULL DEFAULT 1,
    image_proxy_mode TEXT NOT NULL DEFAULT 'direct',
    image_proxy_mode_touched INTEGER NOT NULL DEFAULT 0,
    custom_image_proxy TEXT NOT NULL DEFAULT '',
    subscriptions_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS life_watch_skip_marks (
    owner_id TEXT NOT NULL,
    title_key TEXT NOT NULL,
    segments_json TEXT NOT NULL DEFAULT '[]',
    enabled INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(owner_id, title_key)
);

CREATE TABLE IF NOT EXISTS life_watch_search_history (
    owner_id TEXT NOT NULL,
    query TEXT NOT NULL,
    searched_at TEXT NOT NULL,
    PRIMARY KEY(owner_id, query)
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _bool(value: Any) -> bool:
    return bool(int(value or 0))


def _categories(value: str) -> list[dict[str, Any]]:
    try:
        payload = json.loads(value or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(payload, list):
        return []
    return [item for item in payload if isinstance(item, dict)]


def _string_list(value: str) -> list[str]:
    try:
        payload = json.loads(value or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(payload, list):
        return []
    return [str(item).strip() for item in payload if str(item).strip()]


class WatchStore:
    """SQLite store whose every user-owned read and write includes owner_id."""

    def __init__(
        self,
        db_path: Path,
        *,
        url_validator: Any | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.url_validator = url_validator
        self.sources = WatchSourceRepository(self)
        self.subscriptions = WatchSubscriptionRepository(self)
        self.live_sources = WatchLiveSourceRepository(self)
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.db_path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=5000")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
            health_columns = {
                row["name"]
                for row in db.execute(
                    "PRAGMA table_info(life_watch_health)"
                ).fetchall()
            }
            if "permanent" not in health_columns:
                db.execute(
                    "ALTER TABLE life_watch_health "
                    "ADD COLUMN permanent INTEGER NOT NULL DEFAULT 0"
                )
            setting_columns = {
                row["name"]
                for row in db.execute(
                    "PRAGMA table_info(life_watch_settings)"
                ).fetchall()
            }
            if "subscriptions_json" not in setting_columns:
                db.execute(
                    "ALTER TABLE life_watch_settings "
                    "ADD COLUMN subscriptions_json TEXT NOT NULL DEFAULT '[]'"
                )

    def preferences(self, owner: str) -> WatchPreferences:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM life_watch_settings WHERE owner_id = ?",
                (owner,),
            ).fetchone()
        if row is None:
            return WatchPreferences()
        return WatchPreferences(
            autoplay_next=_bool(row["autoplay_next"]),
            adult_filter=_bool(row["adult_filter"]),
            ad_filter=_bool(row["ad_filter"]),
            recommendation_source=row["recommendation_source"],
            recommendation_source_touched=_bool(
                row["recommendation_source_touched"]
            ),
            douban_categories=_categories(row["douban_categories_json"]),
            subscription_urls=_string_list(row["subscriptions_json"]),
            volume_boost=_bool(row["volume_boost"]),
            mini_progress_bar=_bool(row["mini_progress_bar"]),
            auto_skip_segments=_bool(row["auto_skip_segments"]),
            image_proxy_mode=row["image_proxy_mode"],
            image_proxy_mode_touched=_bool(row["image_proxy_mode_touched"]),
            custom_image_proxy=row["custom_image_proxy"],
            updated_at=row["updated_at"],
        )

    def save_preferences(
        self,
        owner: str,
        payload: dict[str, Any],
    ) -> WatchPreferences:
        allowed = {
            "autoplay_next",
            "adult_filter",
            "ad_filter",
            "recommendation_source",
            "recommendation_source_touched",
            "douban_categories",
            "subscription_urls",
            "volume_boost",
            "mini_progress_bar",
            "auto_skip_segments",
            "image_proxy_mode",
            "image_proxy_mode_touched",
            "custom_image_proxy",
        }
        incoming = {key: value for key, value in payload.items() if key in allowed}
        recommendation = incoming.get("recommendation_source")
        if recommendation is not None and recommendation not in {
            "douban",
            "bangumi",
            "hot-list",
        }:
            raise ValueError("推荐来源无效")
        image_mode = incoming.get("image_proxy_mode")
        if image_mode is not None and image_mode not in {
            "direct",
            "proxy",
            "custom",
        }:
            raise ValueError("图片加载方式无效")
        if "douban_categories" in incoming:
            categories = incoming["douban_categories"]
            if not isinstance(categories, list):
                raise ValueError("豆瓣栏目必须是数组")
            incoming["douban_categories_json"] = json.dumps(
                [item for item in categories if isinstance(item, dict)],
                ensure_ascii=False,
                separators=(",", ":"),
            )
            incoming.pop("douban_categories")
        if "subscription_urls" in incoming:
            urls = incoming["subscription_urls"]
            if not isinstance(urls, list):
                raise ValueError("订阅地址必须是数组")
            incoming["subscriptions_json"] = json.dumps(
                [str(item).strip() for item in urls if str(item).strip()],
                ensure_ascii=False,
                separators=(",", ":"),
            )
            incoming.pop("subscription_urls")
        for key in {
            "autoplay_next",
            "adult_filter",
            "ad_filter",
            "recommendation_source_touched",
            "volume_boost",
            "mini_progress_bar",
            "auto_skip_segments",
            "image_proxy_mode_touched",
        }:
            if key in incoming:
                incoming[key] = 1 if incoming[key] else 0
        incoming["updated_at"] = _now()

        existing = self.preferences(owner)
        base = {
            "owner_id": owner,
            "autoplay_next": int(existing.autoplay_next),
            "adult_filter": int(existing.adult_filter),
            "ad_filter": int(existing.ad_filter),
            "recommendation_source": existing.recommendation_source,
            "recommendation_source_touched": int(
                existing.recommendation_source_touched
            ),
            "douban_categories_json": json.dumps(
                existing.douban_categories,
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            "subscriptions_json": json.dumps(
                existing.subscription_urls,
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            "volume_boost": int(existing.volume_boost),
            "mini_progress_bar": int(existing.mini_progress_bar),
            "auto_skip_segments": int(existing.auto_skip_segments),
            "image_proxy_mode": existing.image_proxy_mode,
            "image_proxy_mode_touched": int(existing.image_proxy_mode_touched),
            "custom_image_proxy": existing.custom_image_proxy,
            "updated_at": incoming["updated_at"],
        }
        base.update(incoming)
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO life_watch_settings (
                    owner_id, autoplay_next, adult_filter, ad_filter,
                    recommendation_source, recommendation_source_touched,
                    douban_categories_json, volume_boost, mini_progress_bar,
                    auto_skip_segments, image_proxy_mode,
                    image_proxy_mode_touched, custom_image_proxy,
                    subscriptions_json, updated_at
                ) VALUES (
                    :owner_id, :autoplay_next, :adult_filter, :ad_filter,
                    :recommendation_source, :recommendation_source_touched,
                    :douban_categories_json, :volume_boost, :mini_progress_bar,
                    :auto_skip_segments, :image_proxy_mode,
                    :image_proxy_mode_touched, :custom_image_proxy,
                    :subscriptions_json, :updated_at
                )
                ON CONFLICT(owner_id) DO UPDATE SET
                    autoplay_next=excluded.autoplay_next,
                    adult_filter=excluded.adult_filter,
                    ad_filter=excluded.ad_filter,
                    recommendation_source=excluded.recommendation_source,
                    recommendation_source_touched=excluded.recommendation_source_touched,
                    douban_categories_json=excluded.douban_categories_json,
                    volume_boost=excluded.volume_boost,
                    mini_progress_bar=excluded.mini_progress_bar,
                    auto_skip_segments=excluded.auto_skip_segments,
                    image_proxy_mode=excluded.image_proxy_mode,
                    image_proxy_mode_touched=excluded.image_proxy_mode_touched,
                    custom_image_proxy=excluded.custom_image_proxy,
                    subscriptions_json=excluded.subscriptions_json,
                    updated_at=excluded.updated_at
                """,
                base,
            )
        return self.preferences(owner)

    def save_history(
        self,
        owner: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        title = str(payload.get("title") or "").strip()
        if not title:
            raise ValueError("标题不能为空")
        source_id = str(payload.get("source_id") or "").strip()
        vod_id = str(payload.get("vod_id") or "").strip()
        now = _now()
        with self._connect() as db:
            existing = db.execute(
                """
                SELECT id FROM life_watch_history
                WHERE owner_id = ? AND source_id = ? AND vod_id = ?
                """,
                (owner, source_id, vod_id),
            ).fetchone()
            history_id = str(existing["id"]) if existing else f"history-{uuid4().hex[:12]}"
            db.execute(
                """
                INSERT INTO life_watch_history (
                    id, owner_id, favorite_id, title, source_id, vod_id,
                    episode_index, position_seconds, duration_seconds, watched_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    favorite_id = excluded.favorite_id,
                    title = excluded.title,
                    episode_index = excluded.episode_index,
                    position_seconds = excluded.position_seconds,
                    duration_seconds = excluded.duration_seconds,
                    watched_at = excluded.watched_at
                """,
                (
                    history_id,
                    owner,
                    str(payload.get("favorite_id") or ""),
                    title[:300],
                    source_id,
                    vod_id,
                    max(0, int(payload.get("episode_index") or 0)),
                    max(0.0, float(payload.get("position_seconds") or 0)),
                    max(0.0, float(payload.get("duration_seconds") or 0)),
                    now,
                ),
            )
        return self.history(owner, limit=1)[0]

    def history(self, owner: str, *, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM life_watch_history
                WHERE owner_id = ?
                ORDER BY watched_at DESC
                LIMIT ?
                """,
                (owner, min(max(1, limit), 500)),
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_history(self, owner: str, history_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM life_watch_history WHERE owner_id = ? AND id = ?",
                (owner, history_id),
            )
            return cursor.rowcount > 0

    def clear_history(self, owner: str) -> int:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM life_watch_history WHERE owner_id = ?",
                (owner,),
            )
            return cursor.rowcount

    def save_progress(
        self,
        owner: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        source_id = str(payload.get("source_id") or "").strip()
        vod_id = str(payload.get("vod_id") or "").strip()
        episode_index = max(0, int(payload.get("episode_index") or 0))
        position_seconds = max(
            0.0,
            float(payload.get("position_seconds") or 0),
        )
        duration_seconds = max(
            0.0,
            float(payload.get("duration_seconds") or 0),
        )
        if duration_seconds > 0 and position_seconds > duration_seconds + 2:
            raise ValueError("播放进度不能超过视频时长")
        now = _now()
        with self._connect() as db:
            row = db.execute(
                """
                SELECT id FROM life_watch_progress
                WHERE owner_id = ? AND source_id = ? AND vod_id = ?
                  AND episode_index = ?
                """,
                (owner, source_id, vod_id, episode_index),
            ).fetchone()
            progress_id = str(row["id"]) if row else f"progress-{uuid4().hex[:12]}"
            db.execute(
                """
                INSERT INTO life_watch_progress (
                    id, owner_id, favorite_id, legacy_show_id, source_id,
                    vod_id, title, episode_index, position_seconds,
                    duration_seconds, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    favorite_id = excluded.favorite_id,
                    title = excluded.title,
                    position_seconds = excluded.position_seconds,
                    duration_seconds = excluded.duration_seconds,
                    updated_at = excluded.updated_at
                """,
                (
                    progress_id,
                    owner,
                    str(payload.get("favorite_id") or ""),
                    str(payload.get("legacy_show_id") or ""),
                    source_id,
                    vod_id,
                    str(payload.get("title") or "")[:300],
                    episode_index,
                    position_seconds,
                    duration_seconds,
                    now,
                ),
            )
        return self.progress(owner, source_id, vod_id, episode_index) or {}

    def upsert_progress(
        self,
        owner: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        return self.save_progress(owner, payload)

    def progress(
        self,
        owner: str,
        source_id: str,
        vod_id: str,
        episode_index: int,
    ) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute(
                """
                SELECT * FROM life_watch_progress
                WHERE owner_id = ? AND source_id = ? AND vod_id = ?
                  AND episode_index = ?
                ORDER BY updated_at DESC LIMIT 1
                """,
                (owner, source_id, vod_id, int(episode_index)),
            ).fetchone()
        return dict(row) if row else None

    def all_progress(self, owner: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM life_watch_progress
                WHERE owner_id = ? ORDER BY updated_at DESC
                """,
                (owner,),
            ).fetchall()
        return [dict(row) for row in rows]

    def add_favorite(
        self,
        owner: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        title = str(payload.get("title") or "").strip()
        if not title:
            raise ValueError("收藏标题不能为空")
        source_id = str(payload.get("source_id") or "").strip()
        vod_id = str(payload.get("vod_id") or "").strip()
        now = _now()
        with self._connect() as db:
            row = None
            if source_id and vod_id:
                row = db.execute(
                    """
                    SELECT id FROM life_watch_favorites
                    WHERE owner_id = ? AND source_id = ? AND vod_id = ?
                    """,
                    (owner, source_id, vod_id),
                ).fetchone()
            favorite_id = (
                str(row["id"]) if row else f"favorite-{uuid4().hex[:12]}"
            )
            db.execute(
                """
                INSERT INTO life_watch_favorites (
                    id, owner_id, legacy_show_id, title, cover, description,
                    type_name, year, region, remarks, note, status,
                    source_id, vod_id, created_at, updated_at
                ) VALUES (?, ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title=excluded.title,
                    cover=excluded.cover,
                    description=excluded.description,
                    type_name=excluded.type_name,
                    year=excluded.year,
                    region=excluded.region,
                    remarks=excluded.remarks,
                    note=excluded.note,
                    status=excluded.status,
                    source_id=excluded.source_id,
                    vod_id=excluded.vod_id,
                    updated_at=excluded.updated_at
                """,
                (
                    favorite_id,
                    owner,
                    title[:300],
                    str(payload.get("cover") or "")[:1000],
                    str(payload.get("description") or "")[:30_000],
                    str(payload.get("type_name") or "")[:120],
                    str(payload.get("year") or "")[:20],
                    str(payload.get("region") or "")[:80],
                    str(payload.get("remarks") or "")[:200],
                    str(payload.get("note") or "")[:2000],
                    str(payload.get("status") or "want")[:20],
                    source_id,
                    vod_id,
                    now,
                    now,
                ),
            )
        return next(
            item
            for item in self.favorites(owner)
            if item["id"] == favorite_id
        )

    def favorites(self, owner: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM life_watch_favorites "
                "WHERE owner_id = ? ORDER BY updated_at DESC",
                (owner,),
            ).fetchall()
        return [dict(row) for row in rows]

    def remove_favorite(self, owner: str, favorite_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM life_watch_favorites "
                "WHERE owner_id = ? AND id = ?",
                (owner, favorite_id),
            )
        return cursor.rowcount > 0

    def set_live_favorite(
        self,
        owner: str,
        channel: dict[str, Any],
        selected: bool,
    ) -> dict[str, Any] | None:
        channel_url = str(channel.get("channel_url") or channel.get("url") or "").strip()
        if not channel_url:
            raise ValueError("频道地址不能为空")
        with self._connect() as db:
            if not selected:
                db.execute(
                    """
                    DELETE FROM life_watch_live_favorites
                    WHERE owner_id = ? AND channel_url = ?
                    """,
                    (owner, channel_url),
                )
                return None
            db.execute(
                """
                INSERT INTO life_watch_live_favorites (
                    owner_id, channel_url, channel_id, name, logo,
                    group_name, tvg_id, source_url, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(owner_id, channel_url) DO UPDATE SET
                    channel_id = excluded.channel_id,
                    name = excluded.name,
                    logo = excluded.logo,
                    group_name = excluded.group_name,
                    tvg_id = excluded.tvg_id,
                    source_url = excluded.source_url,
                    updated_at = excluded.updated_at
                """,
                (
                    owner,
                    channel_url,
                    str(channel.get("channel_id") or channel.get("id") or ""),
                    str(channel.get("name") or "未命名频道")[:120],
                    str(channel.get("logo") or ""),
                    str(channel.get("group_name") or channel.get("group") or "")[:120],
                    str(channel.get("tvg_id") or channel.get("tvgId") or ""),
                    str(channel.get("source_url") or ""),
                    _now(),
                ),
            )
        return next(
            (item for item in self.live_favorites(owner) if item["channel_url"] == channel_url),
            None,
        )

    def live_favorites(self, owner: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM life_watch_live_favorites
                WHERE owner_id = ? ORDER BY updated_at DESC
                """,
                (owner,),
            ).fetchall()
        return [dict(row) for row in rows]

    def record_live_recent(
        self,
        owner: str,
        channel: dict[str, Any],
    ) -> dict[str, Any]:
        channel_url = str(channel.get("channel_url") or channel.get("url") or "").strip()
        if not channel_url:
            raise ValueError("频道地址不能为空")
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO life_watch_live_recent (
                    owner_id, channel_url, channel_id, name, logo,
                    group_name, tvg_id, source_url, watched_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(owner_id, channel_url) DO UPDATE SET
                    channel_id = excluded.channel_id,
                    name = excluded.name,
                    logo = excluded.logo,
                    group_name = excluded.group_name,
                    tvg_id = excluded.tvg_id,
                    source_url = excluded.source_url,
                    watched_at = excluded.watched_at
                """,
                (
                    owner,
                    channel_url,
                    str(channel.get("channel_id") or channel.get("id") or ""),
                    str(channel.get("name") or "未命名频道")[:120],
                    str(channel.get("logo") or ""),
                    str(channel.get("group_name") or channel.get("group") or "")[:120],
                    str(channel.get("tvg_id") or channel.get("tvgId") or ""),
                    str(channel.get("source_url") or ""),
                    _now(),
                ),
            )
            db.execute(
                """
                DELETE FROM life_watch_live_recent
                WHERE owner_id = ? AND channel_url NOT IN (
                    SELECT channel_url FROM life_watch_live_recent
                    WHERE owner_id = ? ORDER BY watched_at DESC LIMIT 20
                )
                """,
                (owner, owner),
            )
        return next(
            (item for item in self.live_recent(owner) if item["channel_url"] == channel_url),
            {},
        )

    def live_recent(self, owner: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM life_watch_live_recent
                WHERE owner_id = ? ORDER BY watched_at DESC LIMIT 20
                """,
                (owner,),
            ).fetchall()
        return [dict(row) for row in rows]

    def skip_mark(self, owner: str, title_key: str) -> dict[str, Any] | None:
        normalized = re.sub(r"[\s\W_]+", "", str(title_key or "").lower())
        with self._connect() as db:
            row = db.execute(
                """
                SELECT * FROM life_watch_skip_marks
                WHERE owner_id = ? AND title_key = ?
                """,
                (owner, normalized),
            ).fetchone()
        if row is None:
            return None
        try:
            segments = json.loads(row["segments_json"] or "[]")
        except (TypeError, ValueError):
            segments = []
        return {
            "owner_id": row["owner_id"],
            "title_key": row["title_key"],
            "segments": segments if isinstance(segments, list) else [],
            "enabled": _bool(row["enabled"]),
            "updated_at": row["updated_at"],
        }

    def save_skip_mark(
        self,
        owner: str,
        title_key: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        normalized = re.sub(r"[\s\W_]+", "", str(title_key or "").lower())
        if not normalized:
            raise ValueError("剧名不能为空")
        segments = payload.get("segments")
        if not isinstance(segments, list):
            raise ValueError("跳过片段必须是数组")
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO life_watch_skip_marks (
                    owner_id, title_key, segments_json, enabled, updated_at
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(owner_id, title_key) DO UPDATE SET
                    segments_json=excluded.segments_json,
                    enabled=excluded.enabled,
                    updated_at=excluded.updated_at
                """,
                (
                    owner,
                    normalized,
                    json.dumps(segments, ensure_ascii=False, separators=(",", ":")),
                    1 if payload.get("enabled", True) else 0,
                    _now(),
                ),
            )
        return self.skip_mark(owner, normalized) or {}

    def migrate_legacy_shows(self, owner: str) -> int:
        with self._connect() as db:
            exists = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='life_shows'"
            ).fetchone()
            if exists is None:
                return 0
            rows = db.execute(
                "SELECT * FROM life_shows WHERE owner_id = ? ORDER BY created_at",
                (owner,),
            ).fetchall()
            migrated = 0
            for row in rows:
                now = _now()
                favorite_id = f"legacy-favorite-{row['id']}"
                cursor = db.execute(
                    """
                    INSERT OR IGNORE INTO life_watch_favorites (
                        id, owner_id, legacy_show_id, title, type_name, note,
                        status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        favorite_id,
                        owner,
                        row["id"],
                        row["title"],
                        row["kind"],
                        row["note"],
                        row["status"],
                        row["created_at"],
                        row["updated_at"],
                    ),
                )
                if cursor.rowcount <= 0:
                    continue
                migrated += 1
                episode_index = max(0, int(row["progress_current"] or 0) - 1)
                db.execute(
                    """
                    INSERT OR REPLACE INTO life_watch_progress (
                        id, owner_id, favorite_id, legacy_show_id, title,
                        episode_index, position_seconds, duration_seconds, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?)
                    """,
                    (
                        f"legacy-progress-{row['id']}",
                        owner,
                        favorite_id,
                        row["id"],
                        row["title"],
                        episode_index,
                        now,
                    ),
                )
        return migrated

    def get_probe_cache(
        self,
        owner: str,
        kind: str,
        cache_key: str,
    ) -> dict[str, Any] | None:
        now = datetime.now(timezone.utc)
        with self._connect() as db:
            row = db.execute(
                """
                SELECT payload_json, expires_at
                FROM life_watch_probe_cache
                WHERE owner_id = ? AND kind = ? AND cache_key = ?
                """,
                (owner, kind, cache_key),
            ).fetchone()
        if row is None:
            return None
        try:
            expires_at = datetime.fromisoformat(row["expires_at"])
        except ValueError:
            return None
        if expires_at <= now:
            return None
        try:
            payload = json.loads(row["payload_json"])
        except (TypeError, ValueError):
            return None
        return payload if isinstance(payload, dict) else None

    def set_probe_cache(
        self,
        owner: str,
        kind: str,
        cache_key: str,
        payload: dict[str, Any],
        *,
        ttl_seconds: int,
    ) -> None:
        now = datetime.now(timezone.utc)
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO life_watch_probe_cache (
                    owner_id, kind, cache_key, payload_json, expires_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(owner_id, kind, cache_key) DO UPDATE SET
                    payload_json=excluded.payload_json,
                    expires_at=excluded.expires_at,
                    updated_at=excluded.updated_at
                """,
                (
                    owner,
                    kind,
                    cache_key,
                    json.dumps(
                        payload,
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                    (now + timedelta(seconds=ttl_seconds)).isoformat(
                        timespec="seconds"
                    ),
                    now.isoformat(timespec="seconds"),
                ),
            )

    def record_search(self, owner: str, query: str) -> str:
        clean = " ".join(str(query or "").split())[:120]
        if not clean:
            raise ValueError("搜索关键词不能为空")
        now = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO life_watch_search_history(owner_id, query, searched_at)
                VALUES (?, ?, ?)
                ON CONFLICT(owner_id, query) DO UPDATE SET
                    searched_at=excluded.searched_at
                """,
                (owner, clean, now),
            )
        return clean

    def search_history(self, owner: str, *, limit: int = 20) -> list[str]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT query FROM life_watch_search_history
                WHERE owner_id = ?
                ORDER BY searched_at DESC
                LIMIT ?
                """,
                (owner, max(1, min(100, int(limit)))),
            ).fetchall()
        return [row["query"] for row in rows]

    def clear_search_history(self, owner: str) -> int:
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM life_watch_search_history WHERE owner_id = ?",
                (owner,),
            )
        return max(0, cursor.rowcount)


def _source_from_row(row: sqlite3.Row) -> WatchSource:
    return WatchSource(
        id=row["id"],
        name=row["name"],
        api_url=row["api_url"],
        detail_url=row["detail_url"],
        adult=bool(row["adult"]),
        selected=bool(row["selected"]),
        enabled=bool(row["enabled"]),
        position=int(row["position"]),
        subscription_id=row["subscription_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _health_from_row(row: sqlite3.Row) -> SourceHealth:
    return SourceHealth(
        source_id=row["source_id"],
        ok=bool(row["ok"]),
        latency_ms=row["latency_ms"],
        error=row["error"],
        fail_streak=int(row["fail_streak"]),
        disable_count=int(row["disable_count"]),
        disabled_until=row["disabled_until"],
        permanent=bool(row["permanent"]),
        manual_disabled=bool(row["manual_disabled"]),
        checked_at=row["checked_at"],
    )


class WatchSourceRepository:
    """CRUD and health ladder for one owner's point-video sources."""

    def __init__(self, store: WatchStore) -> None:
        self.store = store

    def _validate_url(self, value: str) -> str:
        parsed = urlsplit(str(value or "").strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("来源地址必须是 HTTP 或 HTTPS")
        validator = self.store.url_validator or validate_public_url
        return str(validator(value))

    def list(self, owner: str) -> list[WatchSource]:
        with self.store._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM life_watch_sources
                WHERE owner_id = ?
                ORDER BY position, created_at, id
                """,
                (owner,),
            ).fetchall()
        return [_source_from_row(row) for row in rows]

    def get(self, owner: str, source_id: str) -> WatchSource | None:
        with self.store._connect() as db:
            row = db.execute(
                "SELECT * FROM life_watch_sources "
                "WHERE owner_id = ? AND id = ?",
                (owner, source_id),
            ).fetchone()
        return _source_from_row(row) if row else None

    def create(
        self,
        owner: str,
        payload: dict[str, Any],
    ) -> WatchSource:
        name = str(payload.get("name") or "").strip()[:120]
        api_url = str(payload.get("api_url") or "").strip()[:1500]
        detail_url = str(payload.get("detail_url") or "").strip()[:1500]
        if not name:
            raise ValueError("来源名称不能为空")
        api_url = self._validate_url(api_url)
        if detail_url:
            detail_url = self._validate_url(detail_url)
        now = _now()
        with self.store._connect() as db:
            existing = db.execute(
                """
                SELECT * FROM life_watch_sources
                WHERE owner_id = ? AND api_url = ? AND source_kind = 'apple-cms'
                """,
                (owner, api_url),
            ).fetchone()
            if existing:
                return _source_from_row(existing)
            source_id = str(payload.get("id") or f"source-{uuid4().hex[:12]}")
            db.execute(
                """
                INSERT INTO life_watch_sources (
                    id, owner_id, name, api_url, detail_url, source_kind,
                    selected, adult, enabled, position, subscription_id,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'apple-cms', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_id,
                    owner,
                    name,
                    api_url,
                    detail_url,
                    1 if payload.get("selected", True) else 0,
                    1 if payload.get("adult", False) else 0,
                    1 if payload.get("enabled", True) else 0,
                    int(payload.get("position") or 0),
                    str(payload.get("subscription_id") or ""),
                    now,
                    now,
                ),
            )
            db.execute(
                """
                INSERT OR IGNORE INTO life_watch_health (
                    owner_id, source_id, ok, latency_ms, error, fail_streak,
                    disable_count, disabled_until, permanent, manual_disabled,
                    checked_at
                ) VALUES (?, ?, 0, NULL, '', 0, 0, NULL, 0, 0, ?)
                """,
                (owner, source_id, now),
            )
        source = self.get(owner, source_id)
        assert source is not None
        return source

    def update(
        self,
        owner: str,
        source_id: str,
        payload: dict[str, Any],
    ) -> WatchSource:
        current = self.get(owner, source_id)
        if current is None:
            raise LookupError("点播源不存在")
        name = str(payload.get("name", current.name)).strip()[:120]
        if not name:
            raise ValueError("来源名称不能为空")
        api_url = self._validate_url(
            str(payload.get("api_url", current.api_url)).strip()
        )
        detail_url = str(payload.get("detail_url", current.detail_url)).strip()
        if detail_url:
            detail_url = self._validate_url(detail_url)
        now = _now()
        with self.store._connect() as db:
            db.execute(
                """
                UPDATE life_watch_sources SET
                    name = ?, api_url = ?, detail_url = ?, selected = ?,
                    adult = ?, enabled = ?, position = ?, updated_at = ?
                WHERE owner_id = ? AND id = ?
                """,
                (
                    name,
                    api_url,
                    detail_url,
                    1
                    if payload.get("selected", current.selected)
                    else 0,
                    1 if payload.get("adult", current.adult) else 0,
                    1 if payload.get("enabled", current.enabled) else 0,
                    int(payload.get("position", current.position) or 0),
                    now,
                    owner,
                    source_id,
                ),
            )
        updated = self.get(owner, source_id)
        assert updated is not None
        return updated

    def delete(
        self,
        owner: str,
        source_id: str,
    ) -> dict[str, Any] | None:
        source = self.get(owner, source_id)
        if source is None:
            return None
        health = self.health(owner, source_id)
        with self.store._connect() as db:
            db.execute(
                "DELETE FROM life_watch_sources WHERE owner_id = ? AND id = ?",
                (owner, source_id),
            )
        return {
            "source": asdict(source),
            "health": asdict(health) if health else None,
        }

    def delete_imported(self, owner: str, subscription_id: str) -> int:
        with self.store._connect() as db:
            cursor = db.execute(
                "DELETE FROM life_watch_sources "
                "WHERE owner_id = ? AND subscription_id = ?",
                (owner, subscription_id),
            )
        return cursor.rowcount

    def restore(self, owner: str, snapshot: dict[str, Any]) -> WatchSource:
        raw = snapshot.get("source", snapshot)
        if not isinstance(raw, dict):
            raise ValueError("恢复数据无效")
        source_id = str(raw.get("id") or "").strip()
        name = str(raw.get("name") or "").strip()[:120]
        api_url = self._validate_url(str(raw.get("api_url") or "").strip())
        detail_url = str(raw.get("detail_url") or "").strip()
        if detail_url:
            detail_url = self._validate_url(detail_url)
        if not source_id or not name:
            raise ValueError("恢复数据无效")
        now = _now()
        with self.store._connect() as db:
            db.execute(
                """
                INSERT OR REPLACE INTO life_watch_sources (
                    id, owner_id, name, api_url, detail_url, source_kind,
                    selected, adult, enabled, position, subscription_id,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'apple-cms', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_id,
                    owner,
                    name,
                    api_url,
                    detail_url,
                    1 if raw.get("selected", True) else 0,
                    1 if raw.get("adult", False) else 0,
                    1 if raw.get("enabled", True) else 0,
                    int(raw.get("position") or 0),
                    str(raw.get("subscription_id") or ""),
                    str(raw.get("created_at") or now),
                    now,
                ),
            )
        restored = self.get(owner, source_id)
        assert restored is not None
        return restored

    def health(
        self,
        owner: str,
        source_id: str,
    ) -> SourceHealth | None:
        with self.store._connect() as db:
            row = db.execute(
                "SELECT * FROM life_watch_health "
                "WHERE owner_id = ? AND source_id = ?",
                (owner, source_id),
            ).fetchone()
        return _health_from_row(row) if row else None

    def record_health(
        self,
        owner: str,
        source_id: str,
        ok: bool,
        latency_ms: int | None,
        error: str,
    ) -> SourceHealth:
        if self.get(owner, source_id) is None:
            raise LookupError("点播源不存在")
        current = self.health(owner, source_id)
        fail_streak = 0 if ok else (current.fail_streak if current else 0) + 1
        disable_count = current.disable_count if current else 0
        permanent = bool(current.permanent) if current else False
        disabled_until = current.disabled_until if current else None
        if ok:
            disable_count = max(0, disable_count - 1)
            permanent = False
            if disable_count == 0:
                disabled_until = None
        elif fail_streak >= 2:
            disable_count += 1
            if disable_count == 1:
                disabled_until = (
                    datetime.now(timezone.utc) + timedelta(minutes=30)
                ).isoformat(timespec="seconds")
            elif disable_count == 2:
                disabled_until = (
                    datetime.now(timezone.utc) + timedelta(hours=24)
                ).isoformat(timespec="seconds")
            else:
                disabled_until = None
                permanent = True
        now = _now()
        with self.store._connect() as db:
            db.execute(
                """
                INSERT INTO life_watch_health (
                    owner_id, source_id, ok, latency_ms, error, fail_streak,
                    disable_count, disabled_until, permanent, manual_disabled,
                    checked_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(owner_id, source_id) DO UPDATE SET
                    ok=excluded.ok,
                    latency_ms=excluded.latency_ms,
                    error=excluded.error,
                    fail_streak=excluded.fail_streak,
                    disable_count=excluded.disable_count,
                    disabled_until=excluded.disabled_until,
                    permanent=excluded.permanent,
                    checked_at=excluded.checked_at
                """,
                (
                    owner,
                    source_id,
                    1 if ok else 0,
                    latency_ms,
                    str(error or "")[:500],
                    fail_streak,
                    disable_count,
                    disabled_until,
                    1 if permanent else 0,
                    int(current.manual_disabled) if current else 0,
                    now,
                ),
            )
        health = self.health(owner, source_id)
        assert health is not None
        return health

    def restore_health(self, owner: str, source_id: str) -> SourceHealth:
        if self.get(owner, source_id) is None:
            raise LookupError("点播源不存在")
        now = _now()
        with self.store._connect() as db:
            db.execute(
                """
                UPDATE life_watch_health SET
                    ok = 0, latency_ms = NULL, error = '', fail_streak = 0,
                    disable_count = 0, disabled_until = NULL, permanent = 0,
                    manual_disabled = 0, checked_at = ?
                WHERE owner_id = ? AND source_id = ?
                """,
                (now, owner, source_id),
            )
        health = self.health(owner, source_id)
        assert health is not None
        return health


class WatchSubscriptionRepository:
    def __init__(self, store: WatchStore) -> None:
        self.store = store

    def list(self, owner: str) -> list[dict[str, Any]]:
        with self.store._connect() as db:
            rows = db.execute(
                "SELECT * FROM life_watch_subscriptions "
                "WHERE owner_id = ? ORDER BY created_at, id",
                (owner,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get(self, owner: str, subscription_id: str) -> dict[str, Any] | None:
        with self.store._connect() as db:
            row = db.execute(
                "SELECT * FROM life_watch_subscriptions "
                "WHERE owner_id = ? AND id = ?",
                (owner, subscription_id),
            ).fetchone()
        return dict(row) if row else None

    def create(
        self,
        owner: str,
        *,
        url: str,
        name: str = "",
        refresh_days: int | None = None,
    ) -> dict[str, Any]:
        clean_url = str(url or "").strip()
        validate = self.store.url_validator or validate_public_url
        clean_url = str(validate(clean_url))
        now = _now()
        with self.store._connect() as db:
            existing = db.execute(
                "SELECT * FROM life_watch_subscriptions "
                "WHERE owner_id = ? AND url = ?",
                (owner, clean_url),
            ).fetchone()
            if existing:
                return dict(existing)
            subscription_id = f"subscription-{uuid4().hex[:12]}"
            db.execute(
                """
                INSERT INTO life_watch_subscriptions (
                    id, owner_id, url, name, format, enabled, refresh_days,
                    fail_streak, last_sync_at, last_status, last_error,
                    last_counts_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, '', 1, ?, 0, NULL, '', '', '{}', ?, ?)
                """,
                (
                    subscription_id,
                    owner,
                    clean_url,
                    str(name or "")[:120],
                    (
                        max(1, min(365, int(refresh_days)))
                        if refresh_days is not None
                        else None
                    ),
                    now,
                    now,
                ),
            )
        result = self.get(owner, subscription_id)
        assert result is not None
        return result

    def update(
        self,
        owner: str,
        subscription_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        current = self.get(owner, subscription_id)
        if current is None:
            raise LookupError("订阅不存在")
        enabled = bool(payload.get("enabled", current["enabled"]))
        refresh_days = payload.get("refresh_days", current["refresh_days"])
        if refresh_days is not None:
            refresh_days = max(1, min(365, int(refresh_days)))
        name = str(payload.get("name", current["name"]))[:120]
        with self.store._connect() as db:
            db.execute(
                """
                UPDATE life_watch_subscriptions
                SET name = ?, enabled = ?, refresh_days = ?, updated_at = ?
                WHERE owner_id = ? AND id = ?
                """,
                (
                    name,
                    1 if enabled else 0,
                    refresh_days,
                    _now(),
                    owner,
                    subscription_id,
                ),
            )
        result = self.get(owner, subscription_id)
        assert result is not None
        return result

    def delete(self, owner: str, subscription_id: str) -> bool:
        with self.store._connect() as db:
            cursor = db.execute(
                "DELETE FROM life_watch_subscriptions "
                "WHERE owner_id = ? AND id = ?",
                (owner, subscription_id),
            )
        return cursor.rowcount > 0

    def mark_sync(
        self,
        owner: str,
        subscription_id: str,
        *,
        format_name: str,
        counts: dict[str, int],
        error: str = "",
    ) -> None:
        now = _now()
        with self.store._connect() as db:
            db.execute(
                """
                UPDATE life_watch_subscriptions SET
                    format = ?, last_sync_at = ?, last_status = ?,
                    last_error = ?, last_counts_json = ?,
                    fail_streak = CASE WHEN ? = '' THEN 0 ELSE fail_streak + 1 END,
                    updated_at = ?
                WHERE owner_id = ? AND id = ?
                """,
                (
                    format_name,
                    now,
                    "ok" if not error else "error",
                    error[:500],
                    json.dumps(counts, separators=(",", ":")),
                    error,
                    now,
                    owner,
                    subscription_id,
                ),
            )


class WatchLiveSourceRepository:
    def __init__(self, store: WatchStore) -> None:
        self.store = store

    def list(self, owner: str) -> list[dict[str, Any]]:
        with self.store._connect() as db:
            rows = db.execute(
                "SELECT * FROM life_watch_live_sources "
                "WHERE owner_id = ? ORDER BY created_at, id",
                (owner,),
            ).fetchall()
        return [dict(row) for row in rows]

    def create(
        self,
        owner: str,
        *,
        url: str,
        name: str = "",
        epg: str = "",
        subscription_id: str = "",
        source_id: str = "",
    ) -> dict[str, Any]:
        validate = self.store.url_validator or validate_public_url
        clean_url = str(validate(str(url or "").strip()))
        clean_epg = str(validate(str(epg).strip())) if epg else ""
        now = _now()
        with self.store._connect() as db:
            existing = db.execute(
                "SELECT * FROM life_watch_live_sources "
                "WHERE owner_id = ? AND m3u_url = ?",
                (owner, clean_url),
            ).fetchone()
            if existing:
                return dict(existing)
            item_id = source_id or f"live-{uuid4().hex[:12]}"
            db.execute(
                """
                INSERT INTO life_watch_live_sources (
                    id, owner_id, name, m3u_url, epg_url, enabled, selected,
                    subscription_id, last_sync_at, last_status, last_error,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 1, 1, ?, NULL, '', '', ?, ?)
                """,
                (
                    item_id,
                    owner,
                    str(name or clean_url)[:120],
                    clean_url,
                    clean_epg,
                    subscription_id,
                    now,
                    now,
                ),
            )
        row = self.get(owner, item_id)
        assert row is not None
        return row

    def get(self, owner: str, source_id: str) -> dict[str, Any] | None:
        with self.store._connect() as db:
            row = db.execute(
                "SELECT * FROM life_watch_live_sources "
                "WHERE owner_id = ? AND id = ?",
                (owner, source_id),
            ).fetchone()
        return dict(row) if row else None

    def update(
        self,
        owner: str,
        source_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        current = self.get(owner, source_id)
        if current is None:
            raise LookupError("直播源不存在")
        name = str(payload.get("name", current["name"]))[:120]
        epg = str(payload.get("epg", current["epg_url"]))[:1500]
        validate = self.store.url_validator or validate_public_url
        if epg:
            epg = str(validate(epg))
        enabled = bool(payload.get("enabled", current["enabled"]))
        selected = bool(payload.get("selected", current["selected"]))
        with self.store._connect() as db:
            db.execute(
                """
                UPDATE life_watch_live_sources
                SET name = ?, epg_url = ?, enabled = ?, selected = ?,
                    updated_at = ?
                WHERE owner_id = ? AND id = ?
                """,
                (
                    name,
                    epg,
                    1 if enabled else 0,
                    1 if selected else 0,
                    _now(),
                    owner,
                    source_id,
                ),
            )
        result = self.get(owner, source_id)
        assert result is not None
        return result

    def delete(self, owner: str, source_id: str) -> bool:
        with self.store._connect() as db:
            cursor = db.execute(
                "DELETE FROM life_watch_live_sources "
                "WHERE owner_id = ? AND id = ?",
                (owner, source_id),
            )
        return cursor.rowcount > 0

    def delete_imported(self, owner: str, subscription_id: str) -> int:
        with self.store._connect() as db:
            cursor = db.execute(
                "DELETE FROM life_watch_live_sources "
                "WHERE owner_id = ? AND subscription_id = ?",
                (owner, subscription_id),
            )
        return cursor.rowcount

