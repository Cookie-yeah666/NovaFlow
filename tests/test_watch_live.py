from __future__ import annotations

import threading
import time

from app.life.watch.live import LiveProbe, parse_live_playlist, parse_xmltv
from app.life.watch.store import WatchStore


def test_m3u_live_playlist_parses_groups_logos_and_relative_urls() -> None:
    playlist = parse_live_playlist(
        """#EXTM3U
#EXTINF:-1 tvg-id="cctv1" tvg-name="CCTV1" tvg-logo="/logo.png" group-title="央视",CCTV-1
live/cctv1.m3u8
#EXTINF:-1 group-title="卫视",湖南卫视
https://live.example/hunan.m3u8
""",
        "https://lists.example/tv/list.m3u",
    )

    assert playlist["groups"] == ["卫视", "央视"]
    assert playlist["channels"][0]["id"] == "cctv1"
    assert playlist["channels"][0]["url"] == "https://lists.example/tv/live/cctv1.m3u8"
    assert playlist["channels"][0]["logo"] == "https://lists.example/logo.png"


def test_xmltv_returns_current_and_next_programmes() -> None:
    payload = parse_xmltv(
        """<?xml version="1.0" encoding="UTF-8"?>
<tv>
  <programme channel="cctv1" start="20261205080000 +0800" stop="20261205090000 +0800">
    <title>新闻</title><desc>早间新闻</desc>
  </programme>
  <programme channel="cctv1" start="20261205090000 +0800" stop="20261205100000 +0800">
    <title>节目二</title>
  </programme>
</tv>""",
        "cctv1",
        now=1796428801,
    )

    assert payload["current"]["title"] == "新闻"
    assert payload["next"]["title"] == "节目二"
    assert payload["current"]["isCurrent"] is True
    assert 0 <= payload["current"]["progress"] <= 1
    assert payload["next"]["isCurrent"] is False
    assert len(payload["programs"]) == 2


def test_live_probe_uses_bounded_concurrency(tmp_path) -> None:
    store = WatchStore(tmp_path / "life.db", url_validator=lambda value: value)
    active = 0
    peak = 0
    lock = threading.Lock()

    class SlowClient:
        def get_bytes(self, url, **_kwargs):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.04)
            with lock:
                active -= 1

            from app.life.watch.safety import SafeResponse

            return SafeResponse(
                200,
                url,
                {"content-type": "application/vnd.apple.mpegurl"},
                b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=2400000\n720.m3u8\n",
            )

    probe = LiveProbe(store, SlowClient())
    probe.probe(
        "student-a",
        [
            {
                "id": f"channel-{index}",
                "url": f"https://live.example/{index}.m3u8",
            }
            for index in range(6)
        ],
    )

    assert 1 < peak <= 6
