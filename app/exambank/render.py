"""题目渲染模型：导出层只通过这里读取图片，不直接理解数据库 JSON。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

MAX_MEDIA = 8
MAX_MEDIA_BYTES = 8 * 1024 * 1024
ALLOWED_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".wmf", ".emf"}


def question_media_items(question: dict[str, Any]) -> list[dict[str, Any]]:
    """返回可安全嵌入的 media 条目（路径存在、格式/大小合法）。"""
    media = question.get("media") or []
    if not isinstance(media, list):
        return []
    items: list[dict[str, Any]] = []
    for item in media[:MAX_MEDIA]:
        if not isinstance(item, dict):
            continue
        raw = str(item.get("path") or "").strip()
        if not raw:
            continue
        path = Path(raw)
        try:
            if not path.is_file() or path.suffix.lower() not in ALLOWED_SUFFIXES:
                continue
            if path.stat().st_size > MAX_MEDIA_BYTES:
                continue
        except OSError:
            continue
        items.append(
            {
                "path": path,
                "role": str(item.get("role") or "figure"),
                "caption": str(item.get("caption") or "").strip(),
            }
        )
    return items


def question_media_paths(question: dict[str, Any]) -> list[Path]:
    """返回可安全嵌入的可存在图片路径；坏路径静默跳过。"""
    return [item["path"] for item in question_media_items(question)]


def question_figure_paths(question: dict[str, Any]) -> list[Path]:
    """几何图/架构图等辅助图；题干原图（role=question）不放在题干正文里。"""
    return [
        item["path"]
        for item in question_media_items(question)
        if item["role"] not in {"question", "page"}
    ]


def question_original_paths(question: dict[str, Any]) -> list[Path]:
    """原题对照只用题干裁图；整页图是识别输入，不应塞进每道题。"""
    items = question_media_items(question)
    return [item["path"] for item in items if item["role"] == "question"]


def question_render_blocks(question: dict[str, Any]) -> list[dict[str, Any]]:
    """把题干/选项/图片拆成稳定的渲染块，便于 PDF/DOCX 共用。"""
    blocks: list[dict[str, Any]] = [{"type": "text", "text": str(question.get("question_text") or "")}]
    for index, option in enumerate(question.get("options") or []):
        blocks.append({"type": "text", "text": f"{chr(65 + index)}. {option}"})
    for path in question_figure_paths(question):
        blocks.append({"type": "image", "path": str(path)})
    return blocks
