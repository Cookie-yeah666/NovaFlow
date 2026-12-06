from __future__ import annotations

from datetime import datetime, timezone

from app.life.watch.store import WatchStore
from app.life.watch.search import available_sources
from app.life.watch.models import SearchResult, WatchSource
from app.life.watch.search import WatchSearchService


PUBLIC_URL = "https://source.example/api.php/provide/vod"


def _store(tmp_path) -> WatchStore:
    return WatchStore(
        tmp_path / "life.db",
        url_validator=lambda value: value,
    )


def test_two_timeouts_disable_source_for_thirty_minutes(tmp_path) -> None:
    store = _store(tmp_path)
    source = store.sources.create(
        "student-a",
        {"name": "A", "api_url": PUBLIC_URL},
    )

    first = store.sources.record_health(
        "student-a",
        source.id,
        False,
        None,
        "timeout",
    )
    assert first.disabled_until is None

    second = store.sources.record_health(
        "student-a",
        source.id,
        False,
        None,
        "timeout",
    )
    assert second.disabled_until is not None
    assert second.disable_count == 1
    assert second.permanent is False
    assert datetime.fromisoformat(second.disabled_until) > datetime.now(timezone.utc)


def test_health_ladder_and_success_recovery(tmp_path) -> None:
    store = _store(tmp_path)
    source = store.sources.create(
        "student-a",
        {"name": "A", "api_url": PUBLIC_URL},
    )
    for _ in range(3):
        store.sources.record_health(
            "student-a",
            source.id,
            False,
            None,
            "timeout",
        )
    disabled = store.sources.record_health(
        "student-a",
        source.id,
        False,
        None,
        "timeout",
    )
    assert disabled.permanent is True

    recovered = store.sources.record_health(
        "student-a",
        source.id,
        True,
        120,
        "",
    )
    assert recovered.permanent is False
    assert recovered.disabled_until is None
    assert recovered.disable_count == 2
    assert recovered.fail_streak == 0

    store.sources.record_health("student-a", source.id, True, 110, "")
    recovered = store.sources.record_health(
        "student-a",
        source.id,
        True,
        100,
        "",
    )
    assert recovered.disable_count == 0


def test_manual_restore_clears_health(tmp_path) -> None:
    store = _store(tmp_path)
    source = store.sources.create(
        "student-a",
        {"name": "A", "api_url": PUBLIC_URL},
    )
    store.sources.record_health(
        "student-a",
        source.id,
        False,
        None,
        "timeout",
    )
    store.sources.record_health(
        "student-a",
        source.id,
        False,
        None,
        "timeout",
    )

    restored = store.sources.restore_health("student-a", source.id)
    assert restored.disabled_until is None
    assert restored.fail_streak == 0
    assert restored.disable_count == 0


def test_available_sources_excludes_disabled_and_unselected(tmp_path) -> None:
    store = _store(tmp_path)
    active = store.sources.create(
        "student-a",
        {"name": "active", "api_url": PUBLIC_URL + "?a=1"},
    )
    disabled = store.sources.create(
        "student-a",
        {"name": "disabled", "api_url": PUBLIC_URL + "?a=2"},
    )
    unselected = store.sources.create(
        "student-a",
        {
            "name": "unselected",
            "api_url": PUBLIC_URL + "?a=3",
            "selected": False,
        },
    )
    store.sources.record_health("student-a", disabled.id, False, None, "x")
    store.sources.record_health("student-a", disabled.id, False, None, "x")

    result = available_sources(store, "student-a")
    assert [source.id for source in result] == [active.id]
    assert unselected.id not in {source.id for source in result}


def test_source_crud_delete_undo_and_owner_isolation(tmp_path) -> None:
    store = _store(tmp_path)
    source = store.sources.create(
        "student-a",
        {
            "name": "A",
            "api_url": PUBLIC_URL,
            "detail_url": "https://source.example",
        },
    )
    duplicate = store.sources.create(
        "student-a",
        {"name": "A duplicate", "api_url": PUBLIC_URL},
    )
    assert duplicate.id == source.id
    assert len(store.sources.list("student-a")) == 1

    updated = store.sources.update(
        "student-a",
        source.id,
        {"name": "A2", "selected": False},
    )
    assert updated.name == "A2"
    assert updated.selected is False
    assert store.sources.list("student-b") == []

    snapshot = store.sources.delete("student-a", source.id)
    assert snapshot is not None
    assert store.sources.list("student-a") == []
    assert store.sources.restore("student-a", snapshot).id == source.id
    assert store.sources.delete("student-b", source.id) is None


def test_aggregated_search_keeps_successes_and_orders_exact_titles(tmp_path) -> None:
    store = _store(tmp_path)
    first = store.sources.create(
        "student-a",
        {"name": "first", "api_url": PUBLIC_URL + "?first"},
    )
    broken = store.sources.create(
        "student-a",
        {"name": "broken", "api_url": PUBLIC_URL + "?broken"},
    )

    class FakeAdapter:
        def search(self, source, query, limit, max_pages=5):
            del query, limit, max_pages
            if source.id == broken.id:
                raise TimeoutError("slow source")
            return [
                SearchResult(
                    source.id,
                    source.name,
                    "fuzzy",
                    "另一部示例影片",
                    type_name="剧情",
                ),
                SearchResult(
                    source.id,
                    source.name,
                    "exact",
                    "示例影片",
                    type_name="剧情",
                ),
                SearchResult(
                    source.id,
                    source.name,
                    "exact",
                    "示例影片",
                    type_name="剧情",
                ),
            ]

    page = WatchSearchService(store, FakeAdapter()).search(
        "student-a",
        "示例影片",
        [],
        True,
    )
    assert [item.vod_id for item in page.results] == ["exact", "fuzzy"]
    assert page.failures[0].source_id == broken.id


def test_aggregated_search_filters_adult_results(tmp_path) -> None:
    store = _store(tmp_path)
    source = store.sources.create(
        "student-a",
        {"name": "source", "api_url": PUBLIC_URL},
    )

    class FakeAdapter:
        def search(self, source, query, limit, max_pages=5):
            del query, limit, max_pages
            return [
                SearchResult(
                    source.id,
                    source.name,
                    "adult",
                    "示例影片",
                    type_name="日本伦理",
                ),
                SearchResult(
                    source.id,
                    source.name,
                    "ok",
                    "示例影片",
                    type_name="剧情",
                ),
            ]

    page = WatchSearchService(store, FakeAdapter()).search(
        "student-a",
        "示例影片",
        [],
        True,
    )
    assert [item.vod_id for item in page.results] == ["ok"]
