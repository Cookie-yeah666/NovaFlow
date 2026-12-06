from __future__ import annotations

import json

import pytest

from app.life.watch.safety import SafeResponse
from app.life.watch.store import WatchStore
from app.life.watch.subscriptions import (
    SourceSubscriptionParser,
    SourceSubscriptionService,
)


TVBOX_FIXTURE = {
    "name": "TVBOX 示例",
    "sites": [
        {
            "name": "可导入",
            "api": "https://cms.example/api.php/provide/vod",
            "type": 1,
            "searchable": 1,
        },
        {
            "name": "Spider",
            "api": "csp_Spider",
            "type": 3,
        },
        {
            "name": "不可搜索",
            "api": "https://cms.example/api.php/provide/vod?other",
            "type": 1,
            "searchable": 0,
        },
    ],
    "lives": [
        {"name": "直播", "url": "https://live.example/list.m3u", "type": 0},
        {"name": "TXT", "url": "https://live.example/list.txt", "type": 0},
    ],
}


class FakeClient:
    def __init__(self, payload: object, *, text: str | None = None) -> None:
        self.payload = payload
        self.text = text
        self.calls = 0

    def get_bytes(self, url, **_kwargs):
        self.calls += 1
        content = (
            self.text
            if self.text is not None
            else json.dumps(self.payload, ensure_ascii=False)
        )
        return SafeResponse(
            200,
            url,
            {"content-type": "application/json"},
            content.encode("utf-8"),
        )


def _store(tmp_path) -> WatchStore:
    return WatchStore(tmp_path / "life.db", url_validator=lambda value: value)


def test_tvbox_spider_and_non_m3u_items_are_counted_as_skipped() -> None:
    parsed = SourceSubscriptionParser.parse(TVBOX_FIXTURE)

    assert parsed.format == "tvbox"
    assert [source["name"] for source in parsed.sources] == ["可导入"]
    assert [source["name"] for source in parsed.live_sources] == ["直播"]
    assert parsed.stats["skipped_by_reason"]["spider"] == 1
    assert parsed.stats["skipped_by_reason"]["unsearchable"] == 1
    assert parsed.stats["skipped_by_reason"]["non_m3u_live"] == 1


@pytest.mark.parametrize(
    ("payload", "expected_format"),
    [
        (
            {
                "name": "LibreTV",
                "sources": [
                    {
                        "name": "A",
                        "url": "https://a.example/api.php/provide/vod",
                    }
                ],
                "liveSources": [
                    {
                        "name": "L",
                        "url": "https://live.example/list.m3u",
                    }
                ],
            },
            "libretv",
        ),
        (
            [
                {
                    "name": "目录源",
                    "baseUrl": "https://catalog.example/api.php/provide/vod",
                }
            ],
            "source-catalog",
        ),
    ],
)
def test_libretv_and_catalog_formats(payload, expected_format) -> None:
    parsed = SourceSubscriptionParser.parse(payload)
    assert parsed.format == expected_format
    assert parsed.sources


def test_invalid_subscription_payload_is_rejected() -> None:
    with pytest.raises(ValueError, match="格式"):
        SourceSubscriptionParser.parse({"unknown": []})


def test_subscription_sync_replaces_only_owned_imports(tmp_path) -> None:
    store = _store(tmp_path)
    client = FakeClient(TVBOX_FIXTURE)
    service = SourceSubscriptionService(store, client)
    subscription = service.add("student-a", "https://subs.example/list.json")
    user_source = store.sources.create(
        "student-a",
        {
            "name": "用户自己的源",
            "api_url": "https://custom.example/api.php/provide/vod",
        },
    )

    first = service.sync("student-a", subscription["id"])
    second = service.sync("student-a", subscription["id"])
    sources = store.sources.list("student-a")

    assert first["imported_sources"] == 1
    assert second["imported_sources"] == 1
    assert {source.name for source in sources} == {"可导入", "用户自己的源"}
    assert user_source.id in {source.id for source in sources}

    exported = service.export("student-a")
    assert exported["sources"][0]["url"]
    assert exported["liveSources"][0]["url"].endswith(".m3u")
