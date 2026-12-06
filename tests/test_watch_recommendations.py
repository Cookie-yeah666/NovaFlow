from __future__ import annotations

import json
from uuid import uuid4

from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.life.watch.recommendations import RecommendationService
from app.life.watch.safety import SafeResponse
from app.life.watch.store import WatchStore
from app.main import create_app


def _store(tmp_path) -> WatchStore:
    return WatchStore(tmp_path / "life.db", url_validator=lambda value: value)


class FakeClient:
    def __init__(self, payloads: dict[str, object]) -> None:
        self.payloads = payloads
        self.calls: list[str] = []

    def get_bytes(self, url, **_kwargs):
        self.calls.append(url)
        for fragment, payload in self.payloads.items():
            if fragment in url:
                return SafeResponse(
                    200,
                    url,
                    {"content-type": "application/json"},
                    json.dumps(payload, ensure_ascii=False).encode(),
                )
        return SafeResponse(404, url, {}, b"not found")


def test_bangumi_drops_items_without_title_or_cover(tmp_path) -> None:
    client = FakeClient(
        {
            "api.bgm.tv": [
                {
                    "weekday": {"id": 2, "cn": "星期二"},
                    "items": [
                        {
                            "id": 1,
                            "name_cn": "示例动画",
                            "images": {"large": "https://img.example/1.jpg"},
                            "rating": {"score": 8.25},
                        },
                        {"id": 2, "name": "No cover"},
                        {"id": 3, "images": {"large": "https://img.example/3.jpg"}},
                    ],
                },
                {
                    "weekday": {"id": 8, "cn": "非法"},
                    "items": [
                        {
                            "id": 4,
                            "name": "Invalid day",
                            "images": {"large": "https://img.example/4.jpg"},
                        }
                    ],
                },
            ]
        }
    )
    service = RecommendationService(_store(tmp_path), client)

    result = service.bangumi()
    assert [day["weekday"] for day in result["days"]] == [2]
    assert result["days"][0]["items"] == [
        {
            "id": "1",
            "title": "示例动画",
            "cover": "https://img.example/1.jpg",
            "rating": "8.3",
            "is_tv": True,
        }
    ]
    service.bangumi()
    assert len(client.calls) == 1


def test_douban_and_hot_list_normalize_payloads(tmp_path) -> None:
    client = FakeClient(
        {
            "movie.douban.com": {
                "subjects": [
                    {
                        "id": 10,
                        "title": "示例电影",
                        "cover": "https://img.example/movie.jpg",
                        "rate": "8.8",
                    }
                ]
            },
            "/v2/douban/weekly/movie": {
                "code": 200,
                "data": [
                    {
                        "id": 11,
                        "title": "周榜电影",
                        "cover": "https://img.example/week.jpg",
                        "rating": 7.5,
                    }
                ],
            },
        }
    )
    service = RecommendationService(_store(tmp_path), client)

    douban = service.douban("movie", "热门", 0, 20)
    hot = service.hot_list("douban_movie_weekly")
    assert douban["items"][0]["is_tv"] is False
    assert douban["items"][0]["rating"] == "8.8"
    assert hot["items"][0]["title"] == "周榜电影"
    assert "tag=%E7%83%AD%E9%97%A8" in client.calls[0]


def test_search_history_is_owner_scoped_and_deduplicated(tmp_path) -> None:
    store = _store(tmp_path)
    store.record_search("student-a", "示例影片")
    store.record_search("student-a", "另一部电影")
    store.record_search("student-a", "示例影片")

    assert store.search_history("student-a")[:2] == ["示例影片", "另一部电影"]
    assert len(store.search_history("student-a")) == 2
    assert store.search_history("student-b") == []


def test_recommendation_and_search_history_routes(monkeypatch) -> None:
    monkeypatch.setattr(
        RecommendationService,
        "bangumi",
        lambda _self: {
            "source": "bangumi",
            "days": [{"weekday": 1, "name": "星期一", "items": []}],
        },
    )
    user = AuthUser(
        user_id=f"recommend-{uuid4().hex[:8]}",
        username="recommend",
        name="recommend",
        role="student",
        anonymous=False,
    )
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: user
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/life/watch/recommendations?source=bangumi"
        )
        assert response.status_code == 200, response.text
        assert response.json()["days"][0]["weekday"] == 1

        from app.deps import get_container

        get_container().watch_native.store.record_search(
            user.user_id,
            "示例影片",
        )
        history = client.get("/api/v1/life/watch/search/history")
        assert history.status_code == 200
        assert history.json()["items"] == ["示例影片"]
