from __future__ import annotations

import json

import pytest

from app.life.watch.models import WatchSource
from app.life.watch.safety import SafeResponse
from app.life.watch.sources import (
    CmsSourceAdapter,
    is_relevant,
    normalize_title,
    parse_detail_page_html,
    parse_detail_payload,
    parse_play_url,
    parse_search_payload,
)


SOURCE = WatchSource(
    id="source-a",
    name="示例源",
    api_url="https://source.example/api.php/provide/vod",
)

PLAY_URL_FIXTURE = (
    "中转线路$https://source.example/share/1"
    "$$$高清线路$第1集$https://cdn.example/ep1.m3u8"
    "#第2集$https://cdn.example/ep2.m3u8"
)


def test_play_url_prefers_valid_m3u8_route() -> None:
    episodes = parse_play_url(PLAY_URL_FIXTURE)

    assert [episode.url for episode in episodes] == [
        "https://cdn.example/ep1.m3u8",
        "https://cdn.example/ep2.m3u8",
    ]
    assert episodes[0].name == "第1集"
    assert episodes[0].route == "高清线路"


def test_play_url_falls_back_to_first_valid_route() -> None:
    episodes = parse_play_url(
        "线路一$https://cdn.example/ep1.mp4#线路一$https://cdn.example/ep2.mp4"
        "$$$线路二$https://cdn.example/other.mp4"
    )
    assert [episode.url for episode in episodes] == [
        "https://cdn.example/ep1.mp4",
        "https://cdn.example/ep2.mp4",
    ]


def test_season_suffix_without_space_still_matches() -> None:
    assert is_relevant("庆余年2", "庆余年 第二季")
    assert is_relevant("摔跤吧！爸爸", "摔跤吧!爸爸")
    assert normalize_title("  Hello, World! ") == "helloworld"
    assert not is_relevant("庆余年2", "庆余年12")


def test_search_payload_normalizes_items_and_null_list() -> None:
    items = parse_search_payload(
        {
            "list": [
                {
                    "vod_id": 17,
                    "vod_name": "示例影片",
                    "vod_pic": "https://img.example/post.jpg",
                    "type_name": "剧情",
                    "vod_year": "2026",
                    "vod_area": "中国",
                    "vod_remarks": "更新至10集",
                }
            ]
        },
        SOURCE,
    )
    assert items[0].vod_id == "17"
    assert items[0].source_id == "source-a"
    assert items[0].source_name == "示例源"
    assert parse_search_payload({"list": None}, SOURCE) == []


def test_detail_payload_falls_back_to_m3u8_in_description() -> None:
    detail = parse_detail_payload(
        {
            "list": [
                {
                    "vod_id": "1",
                    "vod_name": "示例影片",
                    "vod_content": "播放：https://cdn.example/fallback.m3u8",
                    "vod_play_url": "",
                }
            ]
        },
        SOURCE,
    )
    assert detail.video_info["title"] == "示例影片"
    assert detail.episodes[0].url == "https://cdn.example/fallback.m3u8"


@pytest.mark.parametrize("payload", [{}, {"list": "invalid"}, {"list": []}])
def test_invalid_detail_payload_is_rejected(payload) -> None:
    with pytest.raises(ValueError):
        parse_detail_payload(payload, SOURCE)


def test_detail_page_html_extracts_title_and_unique_m3u8_links() -> None:
    detail = parse_detail_page_html(
        """
        <html><h1>示例影片</h1><div class="sketch">剧情介绍</div>
        <script>var a='$https://cdn.example/ep1.m3u8';</script>
        <script>var b='$https://cdn.example/ep1.m3u8';</script>
        <script>var c='$https://cdn.example/ep2.m3u8';</script>
        </html>
        """,
        SOURCE,
    )
    assert detail.video_info["title"] == "示例影片"
    assert detail.video_info["desc"] == "剧情介绍"
    assert [episode.url for episode in detail.episodes] == [
        "https://cdn.example/ep1.m3u8",
        "https://cdn.example/ep2.m3u8",
    ]


def test_cms_adapter_builds_encoded_search_and_detail_requests() -> None:
    class FakeSafeClient:
        def __init__(self) -> None:
            self.urls: list[str] = []

        def get_bytes(self, url, **_kwargs):
            self.urls.append(url)
            if "ids=17" in url:
                payload = {
                    "list": [
                        {
                            "vod_id": "17",
                            "vod_name": "示例影片",
                            "vod_play_url": PLAY_URL_FIXTURE,
                        }
                    ]
                }
            else:
                payload = {
                    "list": [
                        {"vod_id": "17", "vod_name": "示例影片"}
                    ]
                }
            return SafeResponse(
                200,
                url,
                {"content-type": "application/json"},
                json.dumps(payload, ensure_ascii=False).encode(),
            )

    fake = FakeSafeClient()
    adapter = CmsSourceAdapter(fake)
    results = adapter.search(SOURCE, "示例 影片", limit=10)
    detail = adapter.detail(SOURCE, "17")

    assert results[0].vod_id == "17"
    assert detail.episodes[0].url.endswith("ep1.m3u8")
    assert "wd=%E7%A4%BA%E4%BE%8B+%E5%BD%B1%E7%89%87" in fake.urls[0]
    assert "ac=detail" in fake.urls[0]
    assert "ids=17" in fake.urls[1]


def test_cms_adapter_reads_multiple_pages_and_deduplicates() -> None:
    class PagedSafeClient:
        def __init__(self) -> None:
            self.urls: list[str] = []

        def get_bytes(self, url, **_kwargs):
            self.urls.append(url)
            page = 2 if "pg=2" in url else 1
            payload = {
                "page": page,
                "pagecount": 2,
                "list": [
                    {
                        "vod_id": "17",
                        "vod_name": "示例影片",
                        "vod_remarks": f"page-{page}",
                    },
                    {
                        "vod_id": "18",
                        "vod_name": "示例影片 第二季",
                    },
                ],
            }
            return SafeResponse(
                200,
                url,
                {"content-type": "application/json"},
                json.dumps(payload, ensure_ascii=False).encode(),
            )

    fake = PagedSafeClient()
    adapter = CmsSourceAdapter(fake)
    results = adapter.search(SOURCE, "示例影片", limit=10, max_pages=3)

    assert len(fake.urls) == 2
    assert [item.vod_id for item in results] == ["17", "18"]
