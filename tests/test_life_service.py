from __future__ import annotations

from datetime import date

import pytest

from app.auth.models import AuthUser
from app.life.service import LifeService


def _user(user_id: str = "student-a") -> AuthUser:
    return AuthUser(user_id=user_id, username=user_id, role="student")


def test_checkin_habits_toggle_and_user_isolation(tmp_path) -> None:
    service = LifeService(tmp_path / "life.db")
    user = _user()
    other = _user("student-b")

    habit = service.create_habit(user, "23:30 前睡觉")
    today = date.today().isoformat()
    toggled = service.toggle_checkin(
        user,
        habit_id=habit["id"],
        checkin_date=today,
    )
    assert toggled["active"] is True

    month = service.checkins(user, today[:7])
    assert month["items"][0]["name"] == "23:30 前睡觉"
    assert month["items"][0]["entries"][today]
    assert month["items"][0]["streak"] == 1
    assert service.checkins(other, today[:7])["items"] == []

    toggled = service.toggle_checkin(
        user,
        habit_id=habit["id"],
        checkin_date=today,
    )
    assert toggled["active"] is False
    assert service.checkins(user, today[:7])["items"][0]["month_count"] == 0


def test_fitness_finance_and_budget(tmp_path) -> None:
    service = LifeService(tmp_path / "life.db")
    user = _user()
    today = date.today().isoformat()

    service.create_fitness(
        user,
        {
            "occurred_on": today,
            "activity": "跑步",
            "minutes": 35,
            "intensity": "中",
            "note": "5 公里",
        },
    )
    fitness = service.fitness(user)
    assert fitness["today_minutes"] == 35
    assert fitness["sessions"] == 1
    assert fitness["streak"] == 1

    service.create_transaction(
        user,
        {
            "occurred_on": today,
            "kind": "income",
            "amount": 1000,
            "category": "兼职",
            "note": "",
        },
    )
    service.create_transaction(
        user,
        {
            "occurred_on": today,
            "kind": "expense",
            "amount": 28.5,
            "category": "餐饮",
            "note": "午饭",
        },
    )
    service.set_budget(user, 800)
    finance = service.finance(user, today[:7])
    assert finance["income"] == 1000
    assert finance["expense"] == 28.5
    assert finance["balance"] == 971.5
    assert finance["monthly_limit"] == 800
    assert finance["category_totals"] == [{"category": "餐饮", "amount": 28.5}]


def test_mood_is_upserted_per_day_and_shows_can_be_shared(tmp_path) -> None:
    service = LifeService(tmp_path / "life.db")
    user = _user()
    today = date.today().isoformat()

    service.upsert_mood(
        user,
        {
            "mood_date": today,
            "mood": 3,
            "energy": 2,
            "sleep_hours": 5.5,
            "note": "有点累",
            "tags": ["疲惫"],
        },
    )
    service.upsert_mood(
        user,
        {
            "mood_date": today,
            "mood": 4,
            "energy": 4,
            "sleep_hours": 7,
            "note": "休息后好多了",
            "tags": ["恢复", "散步"],
        },
    )
    moods = service.moods(user)
    assert len(moods["items"]) == 1
    assert moods["items"][0]["mood"] == 4
    assert moods["items"][0]["tags"] == ["恢复", "散步"]

    show = service.create_show(
        user,
        {
            "title": "漫长的季节",
            "kind": "剧集",
            "status": "watching",
            "progress_current": 5,
            "progress_total": 12,
            "platform": "腾讯视频",
            "rating": 5,
            "note": "节奏和人物都很扎实",
        },
    )
    assert service.shows(user)["watching"] == 1
    updated = service.update_show(
        user,
        show["id"],
        {"progress_current": 6, "status": "watching"},
    )
    assert updated["progress_current"] == 6
    assert updated["progress_total"] == 12
    assert service.delete_show(_user("student-b"), show["id"]) is False
    assert service.delete_show(user, show["id"]) is True


def test_rss_parser_keeps_source_and_link(monkeypatch, tmp_path) -> None:
    payload = b"""<?xml version="1.0" encoding="utf-8"?>
    <rss><channel><item>
      <title>Example headline</title>
      <link>https://example.com/news/1</link>
      <pubDate>Tue, 02 Dec 2026 10:00:00 GMT</pubDate>
    </item></channel></rss>"""

    class FakeResponse:
        content = payload

        def raise_for_status(self) -> None:
            return None

    monkeypatch.setattr(
        "app.life.service.httpx.get",
        lambda *_args, **_kwargs: FakeResponse(),
    )
    service = LifeService(tmp_path / "life.db")
    source = service._parse_feed("Example", "https://example.com/feed.xml")
    assert source["error"] == ""
    assert source["items"] == [
        {
            "title": "Example headline",
            "url": "https://example.com/news/1",
            "source": "Example",
            "published_at": "2026-12-02T10:00:00+00:00",
        }
    ]


def test_saved_topics_are_account_scoped(tmp_path) -> None:
    service = LifeService(tmp_path / "life.db")
    user = _user()
    other = _user("student-b")
    payload = {
        "title": "值得收藏的热点",
        "url": "https://example.com/topic",
        "source": "Example",
        "published_at": date.today().isoformat(),
    }
    saved = service.save_topic(user, payload)
    assert service.overview(user)["saved_topics"] == 1
    assert service.overview(other)["saved_topics"] == 0
    assert service.delete_saved_topic(other, saved["id"]) is False
    assert service.delete_saved_topic(user, saved["id"]) is True


def test_invalid_life_values_are_rejected(tmp_path) -> None:
    service = LifeService(tmp_path / "life.db")
    with pytest.raises(ValueError):
        service.create_habit(_user(), "   ")
    with pytest.raises(ValueError):
        service.upsert_mood(
            _user(),
            {
                "mood": 7,
                "energy": 3,
                "note": "",
                "tags": [],
            },
        )
