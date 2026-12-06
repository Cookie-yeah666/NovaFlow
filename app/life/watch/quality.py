"""Bounded detail-speed and media quality probing."""

from __future__ import annotations

import hashlib
import re
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Iterable
from typing import Any
from urllib.parse import urljoin

from app.life.watch.models import (
    ProbeItem,
    QualityResult,
    VideoDetail,
)
from app.life.watch.store import WatchStore


RESOLUTION_RE = re.compile(r"RESOLUTION=\d+x(\d+)", re.IGNORECASE)
START_CODE_RE = re.compile(b"\x00\x00(?:\x00)?\x01")


def _hls_variant_url(content: str) -> str:
    for line in content.splitlines():
        value = line.strip()
        if value and not value.startswith("#"):
            return value
    return ""


class _BitReader:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload
        self.position = 0

    def read(self, count: int) -> int:
        if count < 0 or self.position + count > len(self.payload) * 8:
            raise ValueError("truncated SPS")
        value = 0
        for _ in range(count):
            byte_index = self.position // 8
            bit_index = 7 - self.position % 8
            value = (value << 1) | (
                (self.payload[byte_index] >> bit_index) & 1
            )
            self.position += 1
        return value

    def ue(self) -> int:
        leading_zeroes = 0
        while self.read(1) == 0:
            leading_zeroes += 1
            if leading_zeroes > 31:
                raise ValueError("invalid exp-golomb value")
        if leading_zeroes == 0:
            return 0
        return (1 << leading_zeroes) - 1 + self.read(leading_zeroes)


def _remove_emulation_prevention(payload: bytes) -> bytes:
    output = bytearray()
    index = 0
    while index < len(payload):
        if (
            index + 2 < len(payload)
            and payload[index : index + 3] == b"\x00\x00\x03"
        ):
            output.extend(b"\x00\x00")
            index += 3
            continue
        output.append(payload[index])
        index += 1
    return bytes(output)


def _sps_height(nal: bytes) -> int | None:
    if len(nal) < 4:
        return None
    reader = _BitReader(_remove_emulation_prevention(nal))
    try:
        profile_idc = reader.read(8)
        reader.read(8)  # constraint flags and reserved bits
        reader.read(8)  # level_idc
        chroma_format_idc = 1
        separate_colour_plane = 0
        if profile_idc in {
            44,
            83,
            86,
            100,
            110,
            118,
            122,
            128,
            134,
            135,
            138,
            139,
            244,
        }:
            chroma_format_idc = reader.ue()
            if chroma_format_idc == 3:
                separate_colour_plane = reader.read(1)
            reader.ue()  # bit_depth_luma_minus8
            reader.ue()  # bit_depth_chroma_minus8
            reader.read(1)  # qpprime_y_zero_transform_bypass_flag
            if reader.read(1):  # seq_scaling_matrix_present_flag
                count = 8 if chroma_format_idc != 3 else 12
                for index in range(count):
                    if not reader.read(1):
                        continue
                    size = 16 if index < 6 else 64
                    last_scale = 8
                    next_scale = 8
                    for _ in range(size):
                        if next_scale != 0:
                            delta = reader.ue()
                            next_scale = (last_scale + delta + 256) % 256
                        last_scale = next_scale or last_scale
        reader.ue()  # log2_max_frame_num_minus4
        pic_order_cnt_type = reader.ue()
        if pic_order_cnt_type == 0:
            reader.ue()  # log2_max_pic_order_cnt_lsb_minus4
        elif pic_order_cnt_type == 1:
            reader.read(1)
            reader.ue()
            reader.ue()
            for _ in range(reader.ue()):
                reader.ue()
        reader.ue()  # max_num_ref_frames
        reader.read(1)  # gaps_in_frame_num_value_allowed_flag
        width_in_mbs = reader.ue() + 1
        height_in_map_units = reader.ue() + 1
        frame_mbs_only = reader.read(1)
        if not frame_mbs_only:
            reader.read(1)  # mb_adaptive_frame_field_flag
        reader.read(1)  # direct_8x8_inference_flag
        crop_left = crop_right = crop_top = crop_bottom = 0
        if reader.read(1):
            crop_left = reader.ue()
            crop_right = reader.ue()
            crop_top = reader.ue()
            crop_bottom = reader.ue()
        width = width_in_mbs * 16
        height = height_in_map_units * 16 * (2 - frame_mbs_only)
        if chroma_format_idc == 0 or separate_colour_plane:
            crop_unit_x = 1
            crop_unit_y = 2 - frame_mbs_only
        else:
            sub_width = 2 if chroma_format_idc in {1, 2} else 1
            sub_height = 2 if chroma_format_idc == 1 else 1
            crop_unit_x = sub_width
            crop_unit_y = sub_height * (2 - frame_mbs_only)
        height -= (crop_top + crop_bottom) * crop_unit_y
        return height if width > 0 and height > 0 else None
    except (IndexError, ValueError):
        return None


def _ts_sps_height(content: bytes) -> int | None:
    matches = list(START_CODE_RE.finditer(content))
    for index, match in enumerate(matches):
        nal_start = match.end()
        if nal_start >= len(content) or (content[nal_start] & 0x1F) != 7:
            continue
        nal_end = (
            matches[index + 1].start()
            if index + 1 < len(matches)
            else len(content)
        )
        height = _sps_height(content[nal_start + 1 : nal_end])
        if height:
            return height
    return None


def _mp4_height(content: bytes) -> int | None:
    def boxes(payload: bytes, start: int = 0, end: int | None = None):
        end = len(payload) if end is None else min(end, len(payload))
        position = start
        while position + 8 <= end:
            size = int.from_bytes(payload[position : position + 4], "big")
            kind = payload[position + 4 : position + 8]
            if size == 1 and position + 16 <= end:
                size = int.from_bytes(payload[position + 8 : position + 16], "big")
                header = 16
            else:
                header = 8
            if size < header or position + size > end:
                break
            yield kind, position + header, position + size
            position += size

    def find_tree(payload: bytes, start: int, end: int, path: list[bytes]):
        for kind, payload_start, box_end in boxes(payload, start, end):
            if kind == path[0]:
                if len(path) == 1:
                    yield payload_start, box_end
                else:
                    yield from find_tree(
                        payload,
                        payload_start,
                        box_end,
                        path[1:],
                    )

    for moov_start, moov_end in find_tree(content, 0, len(content), [b"moov"]):
        for trak_start, trak_end in find_tree(
            content,
            moov_start,
            moov_end,
            [b"trak"],
        ):
            for tkhd_start, tkhd_end in find_tree(
                content,
                trak_start,
                trak_end,
                [b"tkhd"],
            ):
                size = tkhd_end - tkhd_start
                if size < 84:
                    continue
                version = content[tkhd_start]
                offset = 88 if version == 1 else 76
                if tkhd_start + offset + 8 > tkhd_end:
                    continue
                height_fixed = int.from_bytes(
                    content[tkhd_start + offset + 4 : tkhd_start + offset + 8],
                    "big",
                )
                height = height_fixed >> 16
                if height > 0:
                    return height
    return None


def extract_video_height(content: bytes) -> int | None:
    mp4_height = _mp4_height(content)
    if mp4_height:
        return mp4_height
    ts_height = _ts_sps_height(content)
    if ts_height:
        return ts_height
    text = content[:2_000_000].decode("utf-8", errors="ignore")
    if "#EXTM3U" in text:
        heights = [int(value) for value in RESOLUTION_RE.findall(text)]
        return max(heights) if heights else None
    return None


class QualityProbe:
    """Resolve episodes, deduplicate identical URLs, and cache probe results."""

    def __init__(
        self,
        store: WatchStore,
        adapter: Any,
        client: Any,
        *,
        timeout: float = 12,
        max_bytes: int = 4 * 1024 * 1024,
        cache_seconds: int = 24 * 60 * 60,
    ) -> None:
        self.store = store
        self.adapter = adapter
        self.client = client
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.cache_seconds = cache_seconds

    def _resolve_url(
        self,
        owner: str,
        item: ProbeItem,
    ) -> tuple[str, str]:
        source = self.store.sources.get(owner, item.source_id)
        if source is None:
            return "", "点播源不存在"
        try:
            detail: VideoDetail = self.adapter.detail(source, item.vod_id)
        except Exception as exc:  # noqa: BLE001
            return "", str(exc)[:500] or type(exc).__name__
        if not detail.episodes:
            return "", "来源没有可用剧集"
        index = max(0, min(int(item.episode_index), len(detail.episodes) - 1))
        return detail.episodes[index].url, ""

    def _probe_url(self, owner: str, url: str) -> tuple[int | None, str, bool]:
        cache_key = hashlib.sha256(url.encode("utf-8")).hexdigest()
        cached = self.store.get_probe_cache(owner, "quality", cache_key)
        if cached is not None:
            return cached.get("height"), str(cached.get("error") or ""), True
        try:
            response = self.client.get_bytes(
                url,
                max_bytes=self.max_bytes,
                timeout=self.timeout,
                headers={
                    "Accept": (
                        "application/vnd.apple.mpegurl,application/x-mpegURL,"
                        "video/mp4,video/mp2t,*/*;q=0.8"
                    )
                },
            )
            height = extract_video_height(response.content)
            text = response.content[:2_000_000].decode("utf-8", errors="ignore")
            if "#EXTM3U" in text and height is None:
                variant = _hls_variant_url(text)
                if variant:
                    nested_height, nested_error, _ = self._probe_url(
                        owner,
                        urljoin(url, variant),
                    )
                    height = nested_height
                    if nested_error:
                        return None, nested_error, False
        except Exception as exc:  # noqa: BLE001
            return None, str(exc)[:500] or type(exc).__name__, False
        self.store.set_probe_cache(
            owner,
            "quality",
            cache_key,
            {"height": height, "error": ""},
            ttl_seconds=self.cache_seconds,
        )
        return height, "", False

    def probe(
        self,
        owner: str,
        items: Iterable[ProbeItem],
        cancel: Any | None = None,
    ) -> list[QualityResult]:
        requested = list(items)
        def resolve(item: ProbeItem) -> tuple[ProbeItem, str, str]:
            if cancel is not None and cancel.is_set():
                return item, "", "探测已取消"
            url, error = self._resolve_url(owner, item)
            return item, url, error

        if requested:
            with ThreadPoolExecutor(
                max_workers=min(6, len(requested))
            ) as pool:
                resolved = list(pool.map(resolve, requested))
        else:
            resolved = []
        url_results: dict[str, tuple[int | None, str, bool]] = {}
        for _item, url, _error in resolved:
            if url and url not in url_results:
                url_results[url] = self._probe_url(owner, url)
        results: list[QualityResult] = []
        for item, url, resolve_error in resolved:
            if resolve_error:
                results.append(
                    QualityResult(
                        source_id=item.source_id,
                        vod_id=item.vod_id,
                        episode_index=item.episode_index,
                        url=url,
                        height=None,
                        error=resolve_error,
                        cached=False,
                    )
                )
                continue
            height, error, cached = url_results.get(
                url,
                (None, "探测已取消", False),
            )
            results.append(
                QualityResult(
                    source_id=item.source_id,
                    vod_id=item.vod_id,
                    episode_index=item.episode_index,
                    url=url,
                    height=height,
                    error=error,
                    cached=cached,
                )
            )
        return results
