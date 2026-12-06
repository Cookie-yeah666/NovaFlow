from __future__ import annotations

import sqlite3

from app.life.watch.store import WatchStore


def _create_legacy_show(db_path) -> None:
    with sqlite3.connect(db_path) as db:
        db.execute(
            """
            CREATE TABLE life_shows (
                id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL,
                title TEXT NOT NULL,
                kind TEXT NOT NULL,
                status TEXT NOT NULL,
                progress_current INTEGER NOT NULL DEFAULT 0,
                progress_total INTEGER,
                platform TEXT NOT NULL DEFAULT '',
                rating INTEGER,
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        db.execute(
            """
            INSERT INTO life_shows
                (id, owner_id, title, kind, status, progress_current, progress_total,
                 platform, rating, note, created_at, updated_at)
            VALUES
                ('show-1', 'student-a', '漫长的季节', '剧集', 'watching', 6, 12,
                 '腾讯视频', 5, '节奏扎实', '2026-12-01T00:00:00+00:00',
                 '2026-12-02T00:00:00+00:00')
            """
        )


def test_watch_preferences_are_account_scoped_and_idempotent(tmp_path) -> None:
    db_path = tmp_path / "life.db"
    store = WatchStore(db_path)

    saved = store.save_preferences(
        "student-a",
        {
            "autoplay_next": True,
            "adult_filter": True,
            "recommendation_source": "bangumi",
            "volume_boost": True,
        },
    )

    assert saved.autoplay_next is True
    assert saved.adult_filter is True
    assert saved.recommendation_source == "bangumi"
    assert saved.volume_boost is True
    assert store.preferences("student-a").autoplay_next is True
    assert store.preferences("student-b").recommendation_source == "hot-list"
    assert store.preferences("student-b").volume_boost is False

    reopened = WatchStore(db_path)
    assert reopened.preferences("student-a").recommendation_source == "bangumi"
    with sqlite3.connect(db_path) as db:
        assert db.execute(
            "SELECT COUNT(*) FROM life_watch_settings WHERE owner_id = 'student-a'"
        ).fetchone()[0] == 1


def test_legacy_shows_are_copied_to_favorites_without_deletion(tmp_path) -> None:
    db_path = tmp_path / "life.db"
    _create_legacy_show(db_path)
    store = WatchStore(db_path)

    assert store.migrate_legacy_shows("student-a") == 1
    assert store.migrate_legacy_shows("student-a") == 0

    with sqlite3.connect(db_path) as db:
        db.row_factory = sqlite3.Row
        legacy_count = db.execute(
            "SELECT COUNT(*) FROM life_shows WHERE owner_id = 'student-a'"
        ).fetchone()[0]
        favorite = db.execute(
            "SELECT * FROM life_watch_favorites WHERE owner_id = 'student-a'"
        ).fetchone()
        progress = db.execute(
            "SELECT * FROM life_watch_progress WHERE owner_id = 'student-a'"
        ).fetchone()

    assert legacy_count == 1
    assert favorite["legacy_show_id"] == "show-1"
    assert favorite["title"] == "漫长的季节"
    assert favorite["note"] == "节奏扎实"
    assert progress["episode_index"] == 5
    assert progress["title"] == "漫长的季节"


def test_watch_schema_creates_expected_owner_scoped_tables(tmp_path) -> None:
    db_path = tmp_path / "life.db"
    WatchStore(db_path)

    with sqlite3.connect(db_path) as db:
        tables = {
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }

    assert {
        "life_watch_sources",
        "life_watch_health",
        "life_watch_subscriptions",
        "life_watch_favorites",
        "life_watch_progress",
        "life_watch_history",
        "life_watch_live_sources",
        "life_watch_live_favorites",
        "life_watch_live_recent",
        "life_watch_probe_cache",
        "life_watch_settings",
        "life_watch_skip_marks",
    } <= tables


def test_watch_history_and_progress_are_owner_scoped(tmp_path) -> None:
    store = WatchStore(tmp_path / "life.db")

    saved = store.save_history(
        "student-a",
        {
            "title": "漫长的季节",
            "source_id": "source-1",
            "vod_id": "vod-1",
            "episode_index": 5,
            "position_seconds": 120,
            "duration_seconds": 2400,
        },
    )
    store.save_progress(
        "student-a",
        {
            "source_id": "source-1",
            "vod_id": "vod-1",
            "title": "漫长的季节",
            "episode_index": 5,
            "position_seconds": 120,
            "duration_seconds": 2400,
        },
    )

    assert saved["title"] == "漫长的季节"
    assert store.history("student-a")[0]["episode_index"] == 5
    assert store.progress("student-a", "source-1", "vod-1", 5)["position_seconds"] == 120
    assert store.history("student-b") == []
    assert store.progress("student-b", "source-1", "vod-1", 5) is None

    store.clear_history("student-a")
    assert store.history("student-a") == []


def test_live_favorites_and_recent_are_owner_scoped(tmp_path) -> None:
    store = WatchStore(tmp_path / "life.db")
    channel = {
        "channel_url": "https://live.example/channel.m3u8",
        "channel_id": "cctv1",
        "name": "CCTV-1",
        "group_name": "央视",
    }

    store.set_live_favorite("student-a", channel, True)
    store.record_live_recent("student-a", channel)

    assert store.live_favorites("student-a")[0]["name"] == "CCTV-1"
    assert store.live_recent("student-a")[0]["channel_id"] == "cctv1"
    assert store.live_favorites("student-b") == []
    assert store.live_recent("student-b") == []


def test_subscription_urls_are_account_scoped(tmp_path) -> None:
    store = WatchStore(tmp_path / "life.db")
    saved = store.save_preferences(
        "student-a",
        {
            "subscription_urls": [
                "https://sources.example/list.json",
                "https://sources.example/backup.json",
            ]
        },
    )

    assert saved.subscription_urls == [
        "https://sources.example/list.json",
        "https://sources.example/backup.json",
    ]
    assert store.preferences("student-b").subscription_urls == []


def test_skip_marks_are_account_scoped(tmp_path) -> None:
    store = WatchStore(tmp_path / "life.db")
    saved = store.save_skip_mark(
        "student-a",
        "漫长的季节",
        {
            "enabled": True,
            "segments": [{"type": "opening", "start": 0, "end": 90}],
        },
    )

    assert saved["segments"][0]["end"] == 90
    assert store.skip_mark("student-a", "漫长的季节")["enabled"] is True
    assert store.skip_mark("student-b", "漫长的季节") is None
