from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.life.watch.sources import CmsSourceAdapter
from app.life.watch.models import SearchResult
from app.life.watch.models import Episode, ProbeItem, QualityResult, VideoDetail
from app.life.watch.quality import QualityProbe
from app.main import create_app


def _user(user_id: str) -> AuthUser:
    return AuthUser(
        user_id=user_id,
        username=user_id,
        name=user_id,
        role="student",
        anonymous=False,
    )


def _client(user_id: str) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: _user(user_id)
    return TestClient(app)


def _source_payload() -> dict[str, object]:
    return {
        "name": "测试点播源",
        "api_url": "https://source.example/api.php/provide/vod",
        "detail_url": "https://source.example",
    }


def test_source_crud_and_test_route(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.life.watch.store.validate_public_url",
        lambda value, **_kwargs: value,
    )
    monkeypatch.setattr(
        CmsSourceAdapter,
        "search",
        lambda _self, _source, _query, _limit: [],
    )
    owner = f"watch-source-{uuid4().hex[:8]}"
    with _client(owner) as client:
        created = client.post(
            "/api/v1/life/watch/sources",
            json=_source_payload(),
        )
        assert created.status_code == 200, created.text
        source = created.json()
        assert source["name"] == "测试点播源"
        assert source["selected"] is True

        listed = client.get("/api/v1/life/watch/sources")
        assert listed.status_code == 200
        assert [item["id"] for item in listed.json()["items"]] == [source["id"]]

        tested = client.post(
            "/api/v1/life/watch/sources/test",
            json={"source_id": source["id"]},
        )
        assert tested.status_code == 200, tested.text
        assert tested.json()["ok"] is True
        assert tested.json()["latency_ms"] >= 0

        patched = client.patch(
            f"/api/v1/life/watch/sources/{source['id']}",
            json={"selected": False},
        )
        assert patched.status_code == 200
        assert patched.json()["selected"] is False

        deleted = client.delete(
            f"/api/v1/life/watch/sources/{source['id']}"
        )
        assert deleted.status_code == 200
        restored = client.post(
            "/api/v1/life/watch/sources/restore",
            json={"source": deleted.json()["source"]},
        )
        assert restored.status_code == 200
        assert restored.json()["id"] == source["id"]

    with _client(f"watch-other-{uuid4().hex[:8]}") as other:
        assert other.get("/api/v1/life/watch/sources").json()["items"] == []


def test_search_api_returns_results_failures_and_ndjson(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.life.watch.store.validate_public_url",
        lambda value, **_kwargs: value,
    )

    def fake_search(self, source, query, limit, max_pages=5):
        del self, query, limit, max_pages
        if source.name == "断源":
            raise TimeoutError("timeout")
        return [
            SearchResult(
                source.id,
                source.name,
                "17",
                "示例影片",
                type_name="剧情",
            )
        ]

    monkeypatch.setattr(CmsSourceAdapter, "search", fake_search)
    owner = f"watch-search-{uuid4().hex[:8]}"
    with _client(owner) as client:
        good = client.post(
            "/api/v1/life/watch/sources",
            json={
                "name": "好源",
                "api_url": "https://good.example/api.php/provide/vod",
            },
        ).json()
        broken = client.post(
            "/api/v1/life/watch/sources",
            json={
                "name": "断源",
                "api_url": "https://broken.example/api.php/provide/vod",
            },
        ).json()

        response = client.post(
            "/api/v1/life/watch/search",
            json={
                "query": "示例影片",
                "source_ids": [good["id"], broken["id"]],
                "adult_filter": True,
            },
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["results"][0]["vod_id"] == "17"
        assert payload["failures"][0]["source_id"] == broken["id"]

        streamed = client.post(
            "/api/v1/life/watch/search/stream",
            json={
                "query": "示例影片",
                "source_ids": [good["id"], broken["id"]],
                "adult_filter": True,
            },
        )
        assert streamed.status_code == 200
        events = [
            __import__("json").loads(line)
            for line in streamed.text.strip().splitlines()
        ]
        assert {event["type"] for event in events} == {"source", "done"}
        assert any(event["type"] == "done" and event["results"] for event in events)


def test_watch_search_requires_authenticated_novaflow_user() -> None:
    app = create_app()
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/life/watch/search",
            json={"query": "示例", "source_ids": [], "adult_filter": True},
        )
    assert response.status_code == 401


def test_detail_and_quality_routes(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.life.watch.store.validate_public_url",
        lambda value, **_kwargs: value,
    )
    monkeypatch.setattr(
        CmsSourceAdapter,
        "detail",
        lambda _self, source, vod_id: VideoDetail(
            episodes=[Episode("第1集", "https://cdn.example/ep1.m3u8")],
            video_info={
                "title": "示例影片",
                "source_id": source.id,
                "source_name": source.name,
            },
        ),
    )
    monkeypatch.setattr(
        QualityProbe,
        "probe",
        lambda _self, _owner, items, cancel=None: [
            QualityResult(
                source_id=item.source_id,
                vod_id=item.vod_id,
                episode_index=item.episode_index,
                url="https://cdn.example/ep1.m3u8",
                height=1080,
                error="",
                cached=False,
            )
            for item in items
        ],
    )
    owner = f"watch-quality-{uuid4().hex[:8]}"
    with _client(owner) as client:
        source = client.post(
            "/api/v1/life/watch/sources",
            json={
                "name": "画质源",
                "api_url": "https://quality.example/api.php/provide/vod",
            },
        ).json()
        detail = client.post(
            "/api/v1/life/watch/detail",
            json={"source_id": source["id"], "vod_id": "17"},
        )
        assert detail.status_code == 200, detail.text
        assert detail.json()["episodes"][0]["url"].endswith("ep1.m3u8")

        quality = client.post(
            "/api/v1/life/watch/quality",
            json={
                "items": [
                    {
                        "source_id": source["id"],
                        "vod_id": "17",
                        "episode_index": 0,
                    }
                ]
            },
        )
        assert quality.status_code == 200, quality.text
        assert quality.json()["items"][0]["height"] == 1080


def test_quality_deduplicates_same_upstream_url(tmp_path) -> None:
    from app.life.watch.sources import CmsSourceAdapter as Adapter
    from app.life.watch.store import WatchStore

    store = WatchStore(
        tmp_path / "life.db",
        url_validator=lambda value: value,
    )
    first = store.sources.create(
        "student-a",
        {"name": "A", "api_url": "https://a.example/api"},
    )
    second = store.sources.create(
        "student-a",
        {"name": "B", "api_url": "https://b.example/api"},
    )

    class FakeAdapter:
        def detail(self, source, vod_id):
            return VideoDetail(
                episodes=[
                    Episode("第1集", "https://cdn.example/same.m3u8")
                ],
                video_info={"source_id": source.id, "vod_id": vod_id},
            )

    class FakeSafeClient:
        def __init__(self):
            self.calls = 0

        def get_bytes(self, url, **_kwargs):
            self.calls += 1
            return __import__("app.life.watch.safety", fromlist=["SafeResponse"]).SafeResponse(
                200,
                url,
                {"content-type": "application/vnd.apple.mpegurl"},
                b"#EXTM3U\n#EXT-X-STREAM-INF:RESOLUTION=1920x1080\n1080.m3u8\n",
            )

    fake_client = FakeSafeClient()
    probe = QualityProbe(store, FakeAdapter(), fake_client)
    results = probe.probe(
        "student-a",
        [
            ProbeItem(first.id, "1", 0),
            ProbeItem(second.id, "1", 0),
        ],
    )
    assert fake_client.calls == 1
    assert [item.height for item in results] == [1080, 1080]


def test_quality_missing_height_is_not_a_probe_error(tmp_path) -> None:
    from app.life.watch.store import WatchStore

    store = WatchStore(tmp_path / "life.db", url_validator=lambda value: value)
    source = store.sources.create(
        "student-a",
        {"name": "A", "api_url": "https://a.example/api"},
    )

    class FakeAdapter:
        def detail(self, source, vod_id):
            return VideoDetail(
                episodes=[Episode("第1集", "https://cdn.example/plain.mp4")],
                video_info={"source_id": source.id, "vod_id": vod_id},
            )

    class FakeSafeClient:
        def get_bytes(self, url, **_kwargs):
            from app.life.watch.safety import SafeResponse

            return SafeResponse(200, url, {}, b"not-a-media-header")

    result = QualityProbe(
        store,
        FakeAdapter(),
        FakeSafeClient(),
    ).probe("student-a", [ProbeItem(source.id, "1", 0)])[0]
    assert result.height is None
    assert result.error == ""


def test_quality_timeout_is_reported(tmp_path) -> None:
    from app.life.watch.store import WatchStore

    store = WatchStore(tmp_path / "life.db", url_validator=lambda value: value)
    source = store.sources.create(
        "student-a",
        {"name": "A", "api_url": "https://a.example/api"},
    )

    class FakeAdapter:
        def detail(self, source, vod_id):
            return VideoDetail(
                episodes=[Episode("第1集", "https://cdn.example/slow.m3u8")],
                video_info={"source_id": source.id, "vod_id": vod_id},
            )

    class TimeoutClient:
        def get_bytes(self, url, **_kwargs):
            raise TimeoutError("probe timeout")

    result = QualityProbe(
        store,
        FakeAdapter(),
        TimeoutClient(),
    ).probe("student-a", [ProbeItem(source.id, "1", 0)])[0]
    assert result.height is None
    assert "timeout" in result.error


def test_quality_extracts_resolution_from_mpeg_ts_sps() -> None:
    from app.life.watch.quality import extract_video_height

    def ue(value: int) -> str:
        code = f"{value + 1:b}"
        return f"{'0' * (len(code) - 1)}{code}"

    bits = "".join(
        [
            "0",  # constraint flags
            ue(0),  # seq_parameter_set_id
            ue(0),  # log2_max_frame_num_minus4
            ue(0),  # pic_order_cnt_type
            ue(0),  # log2_max_pic_order_cnt_lsb_minus4
            ue(2),  # max_num_ref_frames
            "0",  # gaps_in_frame_num_value_allowed_flag
            ue(119),  # 120 macroblocks = 1920 pixels
            ue(44),  # 45 macroblocks = 720 pixels
            "1",  # frame_mbs_only_flag
            "1",  # direct_8x8_inference_flag
            "0",  # frame_cropping_flag
            "0",  # vui_parameters_present_flag
        ]
    )
    bits += "1"
    bits += "0" * ((8 - len(bits) % 8) % 8)
    rbsp = bytes(
        int(bits[index : index + 8], 2) for index in range(0, len(bits), 8)
    )
    sps = bytes([0x42, 0x00, 0x1E]) + rbsp
    content = b"\x00\x00\x00\x01\x67" + sps

    assert extract_video_height(content) == 720


def test_quality_resolves_sources_with_bounded_concurrency(tmp_path) -> None:
    import threading
    import time

    from app.life.watch.store import WatchStore

    store = WatchStore(tmp_path / "life.db", url_validator=lambda value: value)
    source_ids = [
        store.sources.create(
            "student-a",
            {
                "name": f"source-{index}",
                "api_url": f"https://source-{index}.example/api",
            },
        ).id
        for index in range(6)
    ]
    active = 0
    peak = 0
    lock = threading.Lock()

    class SlowAdapter:
        def detail(self, source, vod_id):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.04)
            with lock:
                active -= 1
            return VideoDetail(
                episodes=[
                    Episode(
                        "第1集",
                        f"https://cdn.example/{source.id}.m3u8",
                    )
                ],
                video_info={"source_id": source.id, "vod_id": vod_id},
            )

    class ManifestClient:
        def get_bytes(self, url, **_kwargs):
            from app.life.watch.safety import SafeResponse

            return SafeResponse(
                200,
                url,
                {"content-type": "application/vnd.apple.mpegurl"},
                b"#EXTM3U\n#EXT-X-STREAM-INF:RESOLUTION=1280x720\n720.m3u8\n",
            )

    QualityProbe(store, SlowAdapter(), ManifestClient()).probe(
        "student-a",
        [
            ProbeItem(source_id, "1", 0)
            for source_id in source_ids
        ],
    )

    assert 1 < peak <= 6


def test_account_watch_preferences_history_and_live_state_round_trip() -> None:
    owner = f"watch-state-{uuid4().hex[:8]}"
    with _client(owner) as client:
        preferences = client.put(
            "/api/v1/life/watch/preferences",
            json={"autoplay_next": False, "ad_filter": False},
        )
        assert preferences.status_code == 200, preferences.text
        assert preferences.json()["autoplay_next"] is False

        history = client.post(
            "/api/v1/life/watch/history",
            json={
                "title": "漫长的季节",
                "source_id": "source-1",
                "vod_id": "vod-1",
                "episode_index": 5,
                "position_seconds": 120,
                "duration_seconds": 2400,
            },
        )
        assert history.status_code == 200, history.text
        history_id = history.json()["id"]
        assert client.get("/api/v1/life/watch/history").json()["items"][0]["id"] == history_id

        favorite = client.post(
            "/api/v1/life/watch/live/favorites",
            json={
                "channel": {
                    "url": "https://live.example/cctv1.m3u8",
                    "id": "cctv1",
                    "name": "CCTV-1",
                    "group": "央视",
                },
                "selected": True,
            },
        )
        assert favorite.status_code == 200, favorite.text
        recent = client.post(
            "/api/v1/life/watch/live/recent",
            json={
                "channel": {
                    "url": "https://live.example/cctv1.m3u8",
                    "id": "cctv1",
                    "name": "CCTV-1",
                }
            },
        )
        assert recent.status_code == 200, recent.text

        assert client.delete(f"/api/v1/life/watch/history/{history_id}").status_code == 200
        assert client.get("/api/v1/life/watch/history").json()["items"] == []


def test_local_browser_import_is_owner_scoped_and_idempotent(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.life.watch.store.validate_public_url",
        lambda value, **_kwargs: value,
    )
    payload = {
        "sources": [
            {
                "name": "导入源",
                "url": "https://import.example/api.php/provide/vod",
            }
        ],
        "history": [
            {
                "id": "local-history",
                "title": "导入历史",
                "sourceKey": "legacy",
                "vodId": "vod-9",
                "episodeIndex": 2,
                "position": 45,
                "duration": 1800,
            }
        ],
        "preferences": {"autoplay_next": False},
    }
    owner = f"watch-import-{uuid4().hex[:8]}"
    with _client(owner) as client:
        first = client.post("/api/v1/life/watch/import-local", json=payload)
        second = client.post("/api/v1/life/watch/import-local", json=payload)

    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["imported_sources"] == 1
    assert second.json()["imported_sources"] == 0
    assert second.json()["imported_history"] == 0


def test_progress_upsert_validation_and_owner_isolation() -> None:
    owner = f"watch-progress-{uuid4().hex[:8]}"
    payload = {
        "title": "示例影片",
        "source_id": "source-1",
        "vod_id": "vod-1",
        "episode_index": 0,
        "position_seconds": 42,
        "duration_seconds": 2400,
    }
    with _client(owner) as client:
        first = client.put("/api/v1/life/watch/progress", json=payload)
        assert first.status_code == 200, first.text
        assert first.json()["position_seconds"] == 42
        second = client.put(
            "/api/v1/life/watch/progress",
            json={**payload, "position_seconds": 75},
        )
        assert second.status_code == 200
        assert second.json()["position_seconds"] == 75
        invalid = client.put(
            "/api/v1/life/watch/progress",
            json={**payload, "position_seconds": 3000},
        )
        assert invalid.status_code == 422

    with _client(f"watch-other-progress-{uuid4().hex[:8]}") as other:
        state = other.get("/api/v1/life/watch/state").json()
        assert state["progress"] == []


def test_favorites_survive_source_deletion_and_are_owner_scoped(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.life.watch.store.validate_public_url",
        lambda value, **_kwargs: value,
    )
    owner = f"watch-favorite-{uuid4().hex[:8]}"
    with _client(owner) as client:
        source = client.post(
            "/api/v1/life/watch/sources",
            json={
                "name": "收藏源",
                "api_url": "https://fav.example/api.php/provide/vod",
            },
        ).json()
        favorite = client.post(
            "/api/v1/life/watch/favorites",
            json={
                "title": "示例影片",
                "cover": "https://img.example/cover.jpg",
                "source_id": source["id"],
                "vod_id": "vod-1",
                "year": "2026",
            },
        )
        assert favorite.status_code == 200, favorite.text
        favorite_id = favorite.json()["id"]
        client.delete(f"/api/v1/life/watch/sources/{source['id']}")
        listed = client.get("/api/v1/life/watch/favorites")
        assert listed.status_code == 200
        assert listed.json()["items"][0]["title"] == "示例影片"
        assert client.delete(
            f"/api/v1/life/watch/favorites/{favorite_id}"
        ).status_code == 200


def test_watch_status_and_dashboard_are_account_scoped() -> None:
    owner = f"watch-dashboard-{uuid4().hex[:8]}"
    with _client(owner) as client:
        status = client.get("/api/v1/life/watch/status")
        assert status.status_code == 200
        assert status.json()["version"] == "2.24.1"
        dashboard = client.get("/api/v1/life/watch/dashboard")
        assert dashboard.status_code == 200
        assert dashboard.json()["sources"] == []


def test_search_history_is_persisted_per_account_and_can_be_cleared() -> None:
    owner = f"watch-search-history-{uuid4().hex[:8]}"
    with _client(owner) as client:
        searched = client.post(
            "/api/v1/life/watch/search",
            json={
                "query": "漫长 季节",
                "source_ids": [],
                "adult_filter": True,
            },
        )
        assert searched.status_code == 200, searched.text
        history = client.get("/api/v1/life/watch/search/history")
        assert history.status_code == 200
        assert history.json()["items"] == ["漫长 季节"]

        cleared = client.delete("/api/v1/life/watch/search/history")
        assert cleared.status_code == 200
        assert client.get("/api/v1/life/watch/search/history").json()["items"] == []

    with _client(f"watch-other-search-{uuid4().hex[:8]}") as other:
        assert other.get("/api/v1/life/watch/search/history").json()["items"] == []


def test_live_source_crud_and_m3u_export(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.life.watch.store.validate_public_url",
        lambda value, **_kwargs: value,
    )
    owner = f"watch-live-source-{uuid4().hex[:8]}"
    with _client(owner) as client:
        created = client.post(
            "/api/v1/life/watch/live/sources",
            json={
                "name": "测试直播",
                "url": "https://live.example/list.m3u",
                "epg": "https://live.example/epg.xml",
            },
        )
        assert created.status_code == 200, created.text
        source = created.json()
        listed = client.get("/api/v1/life/watch/live/sources")
        assert listed.status_code == 200
        assert listed.json()["items"][0]["name"] == "测试直播"

        patched = client.patch(
            f"/api/v1/life/watch/live/sources/{source['id']}",
            json={"enabled": False},
        )
        assert patched.status_code == 200
        assert patched.json()["enabled"] == 0

        exported = client.post(
            "/api/v1/life/watch/live/export",
            json={
                "channels": [
                    {
                        "name": "CCTV-1",
                        "url": "https://live.example/cctv1.m3u8",
                        "group": "央视",
                    }
                ]
            },
        )
        assert exported.status_code == 200
        assert exported.headers["content-type"].startswith("audio/x-mpegurl")
        assert "#EXTM3U" in exported.text
        assert "CCTV-1" in exported.text

        deleted = client.delete(
            f"/api/v1/life/watch/live/sources/{source['id']}"
        )
        assert deleted.status_code == 200
