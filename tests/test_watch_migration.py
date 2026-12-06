from __future__ import annotations

import sqlite3
from uuid import uuid4

from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.deps import get_container
from app.main import create_app


def _client(owner: str, monkeypatch) -> TestClient:
    monkeypatch.setattr(
        "app.life.watch.store.validate_public_url",
        lambda value, **_kwargs: value,
    )
    app = create_app()
    user = AuthUser(
        user_id=owner,
        username=owner,
        name=owner,
        role="student",
        anonymous=False,
    )
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


def test_watch_config_import_export_round_trip(monkeypatch) -> None:
    owner = f"watch-config-{uuid4().hex[:8]}"
    payload = {
        "version": 1,
        "preferences": {
            "autoplay_next": False,
            "image_proxy_mode": "proxy",
        },
        "sources": [
            {
                "name": "导入源",
                "url": "https://import.example/api.php/provide/vod",
                "detail": "https://import.example",
            }
        ],
        "liveSources": [
            {
                "name": "导入直播",
                "url": "https://live.example/list.m3u",
                "epg": "https://live.example/epg.xml",
            }
        ],
    }
    with _client(owner, monkeypatch) as client:
        imported = client.post("/api/v1/life/watch/config/import", json=payload)
        assert imported.status_code == 200, imported.text
        assert imported.json()["applied_sources"] == 1
        assert imported.json()["applied_live_sources"] == 1

        exported = client.get("/api/v1/life/watch/config/export")
        assert exported.status_code == 200
        body = exported.json()
        assert body["version"] == 1
        assert body["sources"][0]["name"] == "导入源"
        assert body["liveSources"][0]["name"] == "导入直播"
        assert body["preferences"]["autoplay_next"] is False


def test_watch_config_import_reports_skipped_invalid_sources(monkeypatch) -> None:
    owner = f"watch-config-invalid-{uuid4().hex[:8]}"
    with _client(owner, monkeypatch) as client:
        response = client.post(
            "/api/v1/life/watch/config/import",
            json={
                "version": 1,
                "sources": [
                    {"name": "坏地址", "url": "file:///tmp/list.m3u"},
                    {
                        "name": "好地址",
                        "url": "https://good.example/api.php/provide/vod",
                    },
                ],
            },
        )
    assert response.status_code == 200
    assert response.json()["applied_sources"] == 1
    assert response.json()["skipped_sources"] == 1
    assert response.json()["skipped_by_reason"] == {"invalid_url": 1}
    assert response.json()["warnings"]


def test_watch_config_import_rejects_unknown_schema_version(monkeypatch) -> None:
    owner = f"watch-config-version-{uuid4().hex[:8]}"
    with _client(owner, monkeypatch) as client:
        response = client.post(
            "/api/v1/life/watch/config/import",
            json={"version": 2, "sources": []},
        )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "unsupported_config_version"


def test_legacy_life_shows_can_be_migrated_through_native_api(monkeypatch) -> None:
    owner = f"watch-legacy-{uuid4().hex[:8]}"
    with _client(owner, monkeypatch) as client:
        db_path = get_container().settings.life_db_path
        with sqlite3.connect(db_path) as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS life_shows (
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
                "DELETE FROM life_shows WHERE owner_id = ?",
                (owner,),
            )
            db.execute(
                """
                INSERT INTO life_shows (
                    id, owner_id, title, kind, status, progress_current,
                    progress_total, platform, rating, note, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "legacy-show-1",
                    owner,
                    "漫长的季节",
                    "剧集",
                    "watching",
                    6,
                    12,
                    "腾讯视频",
                    5,
                    "节奏扎实",
                    "2026-12-01T00:00:00+00:00",
                    "2026-12-02T00:00:00+00:00",
                ),
            )

        first = client.post("/api/v1/life/watch/migrate-legacy-shows")
        second = client.post("/api/v1/life/watch/migrate-legacy-shows")
        favorites = client.get("/api/v1/life/watch/favorites")

    assert first.status_code == 200, first.text
    assert first.json()["migrated"] == 1
    assert first.json()["legacy_remaining"] == 1
    assert second.status_code == 200, second.text
    assert second.json()["migrated"] == 0

    favorite = favorites.json()["items"][0]
    assert favorite["title"] == "漫长的季节"
    assert favorite["note"] == "节奏扎实"
    assert favorite["legacy_show_id"] == "legacy-show-1"
