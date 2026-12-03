"""Layout-aware local document extraction for the literature domain.

PDF parsing is split into coordinate extraction, layout ordering, OCR, and
asset extraction. PyMuPDF is preferred because it exposes block bounds,
tables, images, formula crops, and page rendering. pdfplumber is the next
choice for table-aware extraction. pypdf is the lightweight compatibility
fallback. OCR tries a local PaddleOCR installation first and then a local
Tesseract CLI; unavailable engines are surfaced in page quality reports.
"""

from __future__ import annotations

import io
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import mimetypes
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterable

from app.literature.errors import LiteratureInputError


MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_STORED_TEXT_CHARS = 1_200_000
MAX_PDF_PAGES = 300
OCR_LOW_CONFIDENCE = 60.0
PADDLE_ENGINE_LOCAL = threading.local()
WINDOWS_OCR_SCRIPT = Path(__file__).with_name("ocr_windows.ps1")
WINDOWS_OCR_CACHE: dict[str, Any] = {}
WINDOWS_OCR_LOCK = threading.Lock()
SUPPORTED_EXTENSIONS = frozenset(
    {".pdf", ".docx", ".txt", ".md", ".markdown", ".html", ".htm", ".tex"}
)

HEADING_ALIASES: dict[str, tuple[str, ...]] = {
    "abstract": ("abstract", "摘要"),
    "background": ("background", "introduction", "研究背景", "引言"),
    "problem": ("research question", "research questions", "研究问题"),
    "objective": ("objective", "objectives", "aim", "研究目标"),
    "gap": ("research gap", "existing research gap", "研究不足"),
    "innovation": ("contribution", "contributions", "novelty", "创新点"),
    "method": (
        "method",
        "methods",
        "methodology",
        "approach",
        "materials and methods",
        "方法",
        "研究方法",
    ),
    "algorithm": ("algorithm", "model architecture", "算法", "模型结构"),
    "dataset": ("dataset", "data", "data source", "数据集", "数据来源"),
    "experiment": ("experiment", "experimental setup", "实验设计"),
    "baseline": ("baseline", "baselines", "comparison", "基线"),
    "metric": ("metric", "metrics", "evaluation metric", "评价指标"),
    "evidence": (
        "results",
        "result",
        "experiments",
        "evaluation",
        "findings",
        "结果",
        "实验结果",
    ),
    "ablation": ("ablation", "ablation study", "消融实验"),
    "limitation": (
        "limitation",
        "limitations",
        "discussion and limitations",
        "局限",
        "局限性",
        "研究不足",
    ),
    "future_work": (
        "future work",
        "future research",
        "未来研究",
        "未来工作",
    ),
    "references": (
        "references",
        "bibliography",
        "参考文献",
    ),
}

CAPTION_RE = re.compile(
    r"^\s*(?:fig(?:ure)?\.?|table|图|表)\s*[\d一二三四五六七八九十]+",
    re.IGNORECASE,
)
FORMULA_RE = re.compile(
    r"(?:\\(?:frac|sum|int|sqrt|begin)|[=∑∫√≤≥±×÷]|"
    r"\b(?:where|s\.t\.)\b|[A-Za-z]\s*=\s*[^.;]{2,})"
)
LIST_RE = re.compile(r"^\s*(?:[-*+•]|\d+[.)]|[A-Za-z][.)])\s+\S")
REFERENCE_ITEM_RE = re.compile(
    r"^\s*\[\d+\]\s+[A-Z][A-Za-z].{8,}"
)
PAGE_NUMBER_RE = re.compile(r"^\s*(?:page\s*)?[-–]?\s*\d{1,4}\s*[-–]?\s*$", re.I)
TABLE_NOTE_RE = re.compile(r"^\s*(?:note|notes|注|说明)[:：]", re.I)
SECTION_RE = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*\.?|[IVX]+\.)\s+"
    r"[A-Z][A-Za-z0-9 ,:;/\-–—]{2,100}$"
)


@dataclass(frozen=True)
class DocumentAsset:
    asset_id: str
    filename: str
    content: bytes
    mime_type: str
    kind: str
    page_number: int
    bbox: list[float] | None = None
    caption_block_id: str | None = None
    content_sha256: str = ""
    width: int = 0
    height: int = 0
    is_decorative: bool = False
    image_role: str = "unknown"
    placement: str = "embedded"
    relationship_id: str | None = None


def _image_asset_metadata(
    content: bytes,
) -> tuple[str, int, int, bool, str]:
    sha256 = hashlib.sha256(content).hexdigest()
    try:
        from PIL import Image, ImageStat

        with Image.open(io.BytesIO(content)) as image:
            width, height = image.size
            converted = image.convert("RGB")
            stat = ImageStat.Stat(converted)
            uniform = max(
                max(channel) - min(channel)
                for channel in stat.extrema
            ) < 3
            role = "unknown"
            if uniform:
                role = "page_background"
            elif (
                max(width, height) / max(1, min(width, height)) > 24
                and min(width, height) <= 8
            ):
                role = "unknown"
            decorative = uniform
    except Exception:
        width, height, decorative, role = 0, 0, False, "unknown"
    return sha256, width, height, decorative, role


def _append_deduped_image_asset(
    assets: list[DocumentAsset],
    asset_ids_by_hash: dict[str, str],
    *,
    content: bytes,
    filename_hint: str,
    mime_type: str,
    kind: str,
    page_number: int,
    bbox: list[float] | None,
    placement: str = "embedded",
    relationship_id: str | None = None,
) -> tuple[str, bool]:
    sha256, width, height, decorative, role = _image_asset_metadata(content)
    existing = asset_ids_by_hash.get(sha256)
    if existing is not None:
        return existing, False
    asset_id = f"{kind}-{sha256[:16]}"
    suffix = Path(filename_hint).suffix or (
        ".png" if kind != "image" else ".bin"
    )
    assets.append(
        DocumentAsset(
            asset_id=asset_id,
            filename=f"{asset_id}{suffix}",
            content=content,
            mime_type=mime_type,
            kind=kind,
            page_number=page_number,
            bbox=bbox,
            content_sha256=sha256,
            width=width,
            height=height,
            is_decorative=decorative,
            image_role=role,
            placement=placement,
            relationship_id=relationship_id,
        )
    )
    asset_ids_by_hash[sha256] = asset_id
    return asset_id, True


@dataclass(frozen=True)
class ExtractedPaper:
    text: str
    title: str
    page_count: int
    file_type: str
    file_size: int
    layout: dict[str, Any] = field(default_factory=dict)
    assets: tuple[DocumentAsset, ...] = ()


@dataclass
class _Line:
    text: str
    bbox: list[float]
    font_size: float = 11.0
    parts: list[tuple[str, list[float]]] = field(default_factory=list)
    bbox_estimated: bool = False


class _HTMLTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.skip_depth = 0

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        del attrs
        if tag in {"script", "style", "noscript"}:
            self.skip_depth += 1
        elif tag in {
            "p",
            "div",
            "section",
            "article",
            "h1",
            "h2",
            "h3",
            "li",
            "br",
        }:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"} and self.skip_depth:
            self.skip_depth -= 1
        elif tag in {
            "p",
            "div",
            "section",
            "article",
            "h1",
            "h2",
            "h3",
            "li",
        }:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skip_depth:
            self.parts.append(data)

    def text(self) -> str:
        return "".join(self.parts)


def _normalize_text(text: str) -> str:
    value = (
        text.replace("\x00", "")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )
    value = re.sub(r"[ \t]+\n", "\n", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()[:MAX_STORED_TEXT_CHARS]


def _decode_text(content: bytes) -> str:
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise LiteratureInputError("文本编码无法识别，请转换为 UTF-8 后重试")


def _text_layer_health(
    text: str,
    *,
    page_width: float,
    page_height: float,
    block_count: int,
    image_count: int,
) -> dict[str, Any]:
    clean = text.strip()
    invalid_chars = sum(
        1
        for char in clean
        if char == "\ufffd"
        or (not char.isprintable() and char not in "\n\t ")
    )
    cid_tokens = len(re.findall(r"\(cid:\d+\)|\\u[0-9a-fA-F]{4}", clean))
    replacement_ratio = invalid_chars / max(1, len(clean))
    cid_ratio = cid_tokens / max(1, len(clean.split()))
    meaningful_chars = sum(
        1
        for char in clean
        if char.isalnum() or "\u4e00" <= char <= "\u9fff"
    )
    area = max(1.0, page_width * page_height)
    density = meaningful_chars / (area / 10_000)
    issues: list[str] = []
    if len(clean) < 20:
        issues.append("text_layer_too_short")
    if block_count == 0:
        issues.append("text_layer_no_blocks")
    if replacement_ratio > 0.02:
        issues.append("text_layer_replacement_characters")
    if cid_ratio > 0.03:
        issues.append("text_layer_cid_garbage")
    return {
        "char_count": len(clean),
        "meaningful_chars": meaningful_chars,
        "density": round(density, 3),
        "replacement_ratio": round(replacement_ratio, 4),
        "cid_ratio": round(cid_ratio, 4),
        "issues": issues,
        "needs_ocr": bool(issues),
    }


def _bbox_width(bbox: Iterable[float]) -> float:
    values = list(bbox)
    return max(0.0, values[2] - values[0])


def _bbox_height(bbox: Iterable[float]) -> float:
    values = list(bbox)
    return max(0.0, values[3] - values[1])


def _bbox_center(bbox: Iterable[float]) -> tuple[float, float]:
    values = list(bbox)
    return ((values[0] + values[2]) / 2, (values[1] + values[3]) / 2)


def _union_bbox(boxes: Iterable[Iterable[float]]) -> list[float]:
    values = [list(box) for box in boxes]
    if not values:
        return [0.0, 0.0, 0.0, 0.0]
    return [
        min(box[0] for box in values),
        min(box[1] for box in values),
        max(box[2] for box in values),
        max(box[3] for box in values),
    ]


def _normalized_rotation(value: Any) -> int:
    try:
        rotation = int(float(value or 0)) % 360
    except (TypeError, ValueError):
        return 0
    return rotation if rotation in {0, 90, 180, 270} else 0


def _visual_page_dimensions(
    source_width: float,
    source_height: float,
    rotation: int,
) -> tuple[float, float]:
    if _normalized_rotation(rotation) in {90, 270}:
        return source_height, source_width
    return source_width, source_height


def _canonical_pdf_box(
    bbox: Iterable[float],
    *,
    source_width: float,
    source_height: float,
    crop_left: float = 0.0,
    crop_bottom: float = 0.0,
    rotation: int = 0,
) -> list[float]:
    """Convert bottom-left PDF-user coordinates to visual bottom-left coordinates."""
    values = [float(item) for item in bbox]
    x0 = min(values[0], values[2]) - crop_left
    y0 = min(values[1], values[3]) - crop_bottom
    x1 = max(values[0], values[2]) - crop_left
    y1 = max(values[1], values[3]) - crop_bottom
    normalized = _normalized_rotation(rotation)
    if normalized == 90:
        return [source_height - y1, x0, source_height - y0, x1]
    if normalized == 180:
        return [
            source_width - x1,
            source_height - y1,
            source_width - x0,
            source_height - y0,
        ]
    if normalized == 270:
        return [y0, source_width - x1, y1, source_width - x0]
    return [x0, y0, x1, y1]


def _flip_vertical_box(
    bbox: Iterable[float],
    *,
    page_height: float,
) -> list[float]:
    values = [float(item) for item in bbox]
    return [
        min(values[0], values[2]),
        page_height - max(values[1], values[3]),
        max(values[0], values[2]),
        page_height - min(values[1], values[3]),
    ]


def _clip_block_to_page(
    block: dict[str, Any],
    *,
    page_width: float,
    page_height: float,
) -> dict[str, Any]:
    bbox = block.get("bbox") or [0, 0, 0, 0]
    x0 = max(0.0, min(page_width, float(bbox[0])))
    y0 = max(0.0, min(page_height, float(bbox[1])))
    x1 = max(x0, min(page_width, float(bbox[2])))
    y1 = max(y0, min(page_height, float(bbox[3])))
    if x1 <= x0:
        x1 = min(page_width, x0 + 0.1)
        x0 = max(0.0, x1 - 0.1)
    if y1 <= y0:
        y1 = min(page_height, y0 + 0.1)
        y0 = max(0.0, y1 - 0.1)
    clipped = [x0, y0, x1, y1]
    if any(abs(clipped[index] - float(bbox[index])) > 0.01 for index in range(4)):
        block["bbox_was_clipped"] = True
        block["source_bbox"] = [round(float(item), 2) for item in bbox]
    block["bbox"] = [round(item, 2) for item in clipped]
    return block


def _pdf_page_geometry_pypdf(page: Any) -> dict[str, Any]:
    media = page.mediabox
    media_box = [
        float(media.left),
        float(media.bottom),
        float(media.right),
        float(media.top),
    ]
    crop = getattr(page, "cropbox", media)
    crop_left = max(float(crop.left), float(media.left))
    crop_bottom = max(float(crop.bottom), float(media.bottom))
    crop_right = min(float(crop.right), float(media.right))
    crop_top = min(float(crop.top), float(media.top))
    if crop_right <= crop_left or crop_top <= crop_bottom:
        crop_left, crop_bottom = media_box[:2]
        crop_right, crop_top = media_box[2:]
    rotation = _normalized_rotation(
        page.get("/Rotate", getattr(page, "rotation", 0))
    )
    source_width = crop_right - crop_left
    source_height = crop_top - crop_bottom
    page_width, page_height = _visual_page_dimensions(
        source_width,
        source_height,
        rotation,
    )
    return {
        "page_width": page_width,
        "page_height": page_height,
        "source_width": source_width,
        "source_height": source_height,
        "crop_left": crop_left,
        "crop_bottom": crop_bottom,
        "crop_box": [crop_left, crop_bottom, crop_right, crop_top],
        "media_box": media_box,
        "rotation": rotation,
    }


def _block(
    page_number: int,
    index: int,
    block_type: str,
    bbox: Iterable[float],
    **extra: Any,
) -> dict[str, Any]:
    canonical_type = {
        "text": "paragraph",
        "formula": "equation",
        "title": "heading",
    }.get(block_type, block_type)
    value = {
        "block_id": f"p{page_number}_b{index}",
        "type": canonical_type,
        "block_type": canonical_type,
        "bbox": [round(float(item), 2) for item in bbox],
        "page_number": page_number,
        "column": "full",
        "confidence": 0.98 if canonical_type != "unknown" else 0.4,
        "source": "text_layer",
        "needs_review": canonical_type == "unknown",
        "reading_order": None,
    }
    if canonical_type != block_type:
        value["legacy_type"] = block_type
    if block_type == "title":
        value["heading_level"] = "document_title"
    value.update({key: item for key, item in extra.items() if item is not None})
    return value


def _heading_kind(line: str) -> str | None:
    normalized = re.sub(
        r"^\s*(?:\d+(?:\.\d+)*\.?|[ivx]+\.)\s*",
        "",
        line,
        flags=re.IGNORECASE,
    ).strip()
    normalized = normalized.rstrip(":：").casefold()
    if len(normalized) > 80:
        return None
    compact = re.sub(r"\s+", " ", normalized)
    for kind, aliases in HEADING_ALIASES.items():
        if compact in {alias.casefold() for alias in aliases}:
            return kind
    return None


def extract_section(text: str, kind: str, *, max_chars: int = 1400) -> str:
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if _heading_kind(line) == kind:
            start = index + 1
            break
    if start is None:
        return ""
    collected: list[str] = []
    for line in lines[start:]:
        if collected and _heading_kind(line) is not None:
            break
        if line.strip():
            collected.append(line.strip())
        if sum(len(item) for item in collected) >= max_chars:
            break
    return " ".join(collected).strip()[:max_chars]


def _layout_blocks(layout: dict[str, Any]) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    for page in layout.get("pages", []):
        blocks.extend(page.get("blocks", []))
    return blocks


def build_local_analysis(
    text: str,
    *,
    provided: dict[str, Any],
    layout: dict[str, Any] | None = None,
) -> dict[str, Any]:
    source = text
    if layout:
        body_parts = [
            str(block.get("text") or block.get("markdown") or "")
            for block in _layout_blocks(layout)
            if block.get("type") not in {"header", "footer", "image"}
        ]
        source = "\n".join(item for item in body_parts if item.strip())
    abstract = extract_section(source, "abstract", max_chars=2600)
    method = extract_section(source, "method", max_chars=3600)
    evidence = extract_section(source, "evidence", max_chars=3000)
    limitation = extract_section(source, "limitation", max_chars=2000)
    overview = (
        str(provided.get("abstract", "")).strip()
        or abstract
        or " ".join(source[:1200].split())
    )
    return {
        "abstract": overview,
        "method": (
            str(provided.get("method", "")).strip()
            or method
            or "原文未识别到独立的方法章节，阅读时应回到原文核对。"
        ),
        "evidence": (
            str(provided.get("evidence", "")).strip()
            or evidence
            or "原文未识别到独立的结果章节，阅读时应回到原文核对。"
        ),
        "limitation": (
            str(provided.get("limitation", "")).strip()
            or limitation
            or "原文未识别到明确的局限章节，不能自动替作者推断不足。"
        ),
    }


def _formula_features(text: str, bbox: Iterable[float]) -> dict[str, Any]:
    clean = re.sub(r"\s+", " ", text).strip()
    equation_number = None
    number_match = re.search(r"\((\d+(?:\.\d+)*)\)\s*$", clean)
    if number_match:
        equation_number = number_match.group(1)
    symbols = sorted(
        set(re.findall(r"[∑∫∏√±≤≥≈≠∞∂∇α-ωΑ-Ω^_{}]", clean))
    )
    inline_candidates = [
        match.group(0)
        for match in re.finditer(
            r"(?<!\w)(?:[A-Za-z]\s*=\s*[^,.;\n]{2,40}|"
            r"[A-Za-z]_\w+|\w+\^\w+)(?!\w)",
            clean,
        )
    ]
    has_matrix = bool(
        re.search(r"\\begin\{(?:matrix|bmatrix|pmatrix)\}|\[\s*\[", clean)
    )
    has_fraction = bool(
        re.search(r"\\frac|(?:\d+\s*/\s*\d+)|[½⅓¼¾]", clean)
    )
    has_integral = "∫" in clean or "\\int" in clean
    has_sum = "∑" in clean or "\\sum" in clean
    raw_structure = clean if (
        "$" in clean
        or "\\" in clean
        or re.search(r"[\^_{}]", clean)
    ) else ""
    return {
        "equation_number": equation_number,
        "multi_line": "\n" in text.strip(),
        "line_count": max(1, len(text.strip().splitlines())),
        "inline_formulas": inline_candidates[:8],
        "symbols": symbols,
        "has_subscript_superscript": bool(re.search(r"[\^_{}]", clean)),
        "has_matrix": has_matrix,
        "has_fraction": has_fraction,
        "has_integral": has_integral,
        "has_sum": has_sum,
        "raw_structure": raw_structure,
        "source_bbox": [round(float(item), 2) for item in bbox],
        "needs_review": not bool(raw_structure),
        "confidence": 0.9 if raw_structure else 0.72,
    }


def _caption_metadata(text: str) -> dict[str, Any]:
    clean = re.sub(r"\s+", " ", text).strip()
    kind = "table" if re.match(r"^\s*(?:table|表)", clean, re.I) else "figure"
    number_match = re.match(
        r"^\s*(?:figure|fig\.?|table|图|表)\s*([A-Za-z]?\d+(?:[.-]\d+)*)",
        clean,
        re.I,
    )
    note = bool(re.match(r"^\s*(?:note|notes|注|说明)[:：]", clean, re.I))
    return {
        "caption_kind": "note" if note else kind,
        "caption_number": number_match.group(1) if number_match else None,
    }


def _table_html(rows: list[list[Any]]) -> str:
    if not rows:
        return "<table></table>"
    body: list[str] = []
    for row_index, row in enumerate(rows):
        tag = "th" if row_index == 0 else "td"
        cells = "".join(
            f"<{tag}>{_html_escape(str(cell or ''))}</{tag}>"
            for cell in row
        )
        body.append(f"<tr>{cells}</tr>")
    return "<table><tbody>" + "".join(body) + "</tbody></table>"


def _pymupdf_table_spans(table: Any) -> list[dict[str, Any]]:
    spans: list[dict[str, Any]] = []
    try:
        for row_index, row in enumerate(getattr(table, "rows", [])):
            cells = list(getattr(row, "cells", []) or [])
            non_empty = [cell for cell in cells if cell is not None]
            for column_index, cell in enumerate(cells):
                if cell is None or not getattr(cell, "bbox", None):
                    continue
                spans.append(
                    {
                        "row": row_index,
                        "column": column_index,
                        "bbox": [
                            round(float(item), 2)
                            for item in cell.bbox
                        ],
                    }
                )
            if len(non_empty) < len(cells):
                spans.append(
                    {
                        "row": row_index,
                        "merged_columns": len(cells) - len(non_empty),
                    }
                )
    except Exception:
        return []
    return spans


def _html_escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _classify_text_block(
    text: str,
    bbox: list[float],
    *,
    page_number: int,
    page_width: float,
    page_height: float,
    font_size: float,
    max_font_size: float,
    bbox_estimated: bool = False,
) -> str:
    clean = re.sub(r"\s+", " ", text).strip()
    if not clean:
        return "text"
    if CAPTION_RE.match(clean) or TABLE_NOTE_RE.match(clean):
        return "caption"
    if (
        PAGE_NUMBER_RE.match(clean)
        and (
            bbox[3] <= page_height * 0.09
            or bbox[1] >= page_height * 0.91
        )
    ):
        return "page_number"
    if _heading_kind(clean) == "references":
        return "reference"
    if len(clean) <= 100 and SECTION_RE.match(clean):
        return "heading"
    if REFERENCE_ITEM_RE.match(clean):
        return "reference"
    if (
        page_number == 1
        and bbox[1] >= page_height * 0.68
        and (
            font_size >= max(14.0, max_font_size * 0.88)
            or (
                not bbox_estimated
                and
                _bbox_width(bbox) >= page_width * 0.55
                and len(clean) <= 240
            )
        )
    ):
        return "title"
    if len(clean) <= 100 and _heading_kind(clean) is not None:
        return "heading"
    if (
        len(clean) >= 6
        and len(clean) <= 120
        and not re.search(r"\d", clean)
        and font_size >= max(12.0, max_font_size * 0.65)
        and page_width * 0.34
        <= _bbox_center(bbox)[0]
        <= page_width * 0.66
        and not clean.endswith((".", "。"))
    ):
        return "heading"
    if FORMULA_RE.search(clean) and (
        len(clean) <= 220
        or len(re.findall(r"[=∑∫√≤≥±×÷^_{}]", clean)) >= 3
    ):
        return "formula"
    if LIST_RE.match(clean):
        return "list"
    if (
        clean.count("\ufffd") / max(1, len(clean)) > 0.1
        or re.search(r"\(cid:\d+\)", clean)
    ):
        return "unknown"
    return "text"


def _cluster_columns(lines: list[dict[str, Any]], page_width: float) -> list[list[dict]]:
    if not lines:
        return []
    ordered = sorted(
        lines,
        key=lambda item: (item["bbox"][0], -item["bbox"][3]),
    )
    gap = max(28.0, page_width * 0.105)
    clusters: list[list[dict[str, Any]]] = []
    starts: list[list[float]] = []
    for line in ordered:
        start = float(line["bbox"][0])
        if not clusters or start - (sum(starts[-1]) / len(starts[-1])) > gap:
            clusters.append([line])
            starts.append([start])
        else:
            clusters[-1].append(line)
            starts[-1].append(start)
    clusters.sort(
        key=lambda cluster: min(item["bbox"][0] for item in cluster)
    )
    return clusters


def _detect_aligned_text_tables(
    lines: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], set[int]]:
    """Recover simple borderless tables drawn as aligned text columns.

    Many generated PDFs (and some journal proofs) expose a visual table only as
    positioned text. PyMuPDF's ruled-table detector cannot see those cells.
    Detect a short run of multi-cell rows when a ``Table N`` caption is directly
    above it, then keep the caption as its own block for association later.
    """
    if len(lines) < 6:
        return [], set()
    ordered = sorted(lines, key=lambda item: (-_bbox_center(item["bbox"])[1], item["bbox"][0]))
    rows: list[list[dict[str, Any]]] = []
    for item in ordered:
        center_y = _bbox_center(item["bbox"])[1]
        if rows and abs(_bbox_center(rows[-1][0]["bbox"])[1] - center_y) <= 2.5:
            rows[-1].append(item)
        else:
            rows.append([item])
    candidate_rows = [
        sorted(row, key=lambda item: item["bbox"][0])
        for row in rows
        if len(row) >= 2
    ]
    tables: list[dict[str, Any]] = []
    consumed: set[int] = set()
    row_index = 0
    while row_index < len(candidate_rows):
        run = [candidate_rows[row_index]]
        row_index += 1
        while row_index < len(candidate_rows):
            previous_y = _bbox_center(run[-1][0]["bbox"])[1]
            current_y = _bbox_center(candidate_rows[row_index][0]["bbox"])[1]
            if previous_y - current_y > 22:
                break
            run.append(candidate_rows[row_index])
            row_index += 1
        if len(run) < 2:
            continue
        top_y = _bbox_center(run[0][0]["bbox"])[1]
        caption = next(
            (
                item
                for item in lines
                if 0 < _bbox_center(item["bbox"])[1] - top_y <= 38
                and re.match(r"^\s*(?:table|表)\s*\d+", str(item.get("text", "")), re.I)
            ),
            None,
        )
        if caption is None:
            continue
        table_rows = [[str(item.get("text", "")).strip() for item in row] for row in run]
        if max(len(row) for row in table_rows) < 2:
            continue
        bbox = [
            min(item["bbox"][0] for row in run for item in row),
            min(item["bbox"][1] for row in run for item in row),
            max(item["bbox"][2] for row in run for item in row),
            max(item["bbox"][3] for row in run for item in row),
        ]
        tables.append(
            {
                "bbox": bbox,
                "rows": table_rows,
                "text": "\n".join(" | ".join(row) for row in table_rows),
            }
        )
        consumed.update(id(item) for row in run for item in row)
    return tables, consumed


def _assign_column_labels(
    columns: list[list[dict[str, Any]]],
) -> dict[str, Any]:
    count = len(columns)
    if count <= 1:
        names = ["full"]
    elif count == 2:
        names = ["left", "right"]
    elif count == 3:
        names = ["left", "middle", "right"]
    else:
        names = [f"col_{index + 1}" for index in range(count)]
    bounds = []
    for index, column in enumerate(columns):
        label = names[index] if count > 1 else "full"
        for block in column:
            block["column"] = label
        bounds.append(
            {
                "column": label,
                "x0": round(min(item["bbox"][0] for item in column), 2),
                "x1": round(max(item["bbox"][2] for item in column), 2),
                "block_count": len(column),
            }
        )
    gutters = [
        round(bounds[index + 1]["x0"] - bounds[index]["x1"], 2)
        for index in range(len(bounds) - 1)
    ]
    return {
        "column_count": count,
        "column_bounds": bounds,
        "gutters": gutters,
    }


def _order_elements(
    elements: list[dict[str, Any]],
    page_width: float,
) -> tuple[list[dict[str, Any]], str, dict[str, Any]]:
    body = [
        item
        for item in elements
        if item.get("type") not in {"header", "footer", "page_number"}
    ]
    header_footer = [
        item
        for item in elements
        if item.get("type") in {"header", "footer", "page_number"}
    ]
    body.sort(key=lambda item: (-item["bbox"][3], item["bbox"][0]))
    full = []
    for item in body:
        trusted_width = not bool(item.get("bbox_estimated"))
        centered_heading = (
            item.get("type") in {"title", "heading"}
            and page_width * 0.25
            <= _bbox_center(item["bbox"])[0]
            <= page_width * 0.75
            and page_width * 0.15 <= item["bbox"][0]
            and item["bbox"][2] <= page_width * 0.85
        )
        actual_wide_visual = (
            trusted_width
            and item.get("type") in {"image", "table", "equation"}
            and _bbox_width(item["bbox"]) >= page_width * 0.58
        )
        # Long body lines can visually cross the midpoint without being a
        # full-width barrier. Only headings, centered titles and wide visual
        # objects split column bands; body text is clustered by its x origin.
        if actual_wide_visual or centered_heading:
            item["full_span_reason"] = (
                "centered_heading"
                if centered_heading
                else "trusted_geometry"
            )
            full.append(item)
    full_ids = {item["block_id"] for item in full}
    initial_narrow = [item for item in body if item not in full]
    for item in initial_narrow:
        if item.get("type") != "heading":
            continue
        center_y = _bbox_center(item["bbox"])[1]
        line_height = max(8.0, _bbox_height(item["bbox"]))
        right_peers = [
            candidate
            for candidate in initial_narrow
            if candidate is not item
            and _bbox_center(candidate["bbox"])[0] >= page_width * 0.52
            and abs(_bbox_center(candidate["bbox"])[1] - center_y)
            <= line_height * 2.2
        ]
        left_peers = [
            candidate
            for candidate in initial_narrow
            if candidate is not item
            and _bbox_center(candidate["bbox"])[0] < page_width * 0.52
            and abs(_bbox_center(candidate["bbox"])[1] - center_y)
            <= line_height * 2.2
        ]
        if left_peers and not right_peers:
            item["full_span_reason"] = "heading_without_parallel_right_column"
            full.append(item)
    full.extend(
        item
        for item in body
        if item.get("type") == "caption"
        and item.get("target_block_id") in full_ids
        and item not in full
    )
    full.sort(key=lambda item: (-item["bbox"][3], item["bbox"][0]))
    narrow = [item for item in body if item not in full]
    column_counts: list[int] = []
    band_reports: list[dict[str, Any]] = []
    ordered: list[dict[str, Any]] = []
    upper = float("inf")
    for separator in full:
        separator_top = separator["bbox"][3]
        band = [
            item
            for item in narrow
            if separator["bbox"][1] < _bbox_center(item["bbox"])[1] < upper
        ]
        columns = _cluster_columns(band, page_width)
        report = _assign_column_labels(columns)
        column_counts.append(len(columns))
        if columns:
            band_reports.append(report)
        for column in columns:
            ordered.extend(sorted(column, key=lambda item: -item["bbox"][3]))
        separator["column"] = "full"
        ordered.append(separator)
        upper = separator_top
    lower_band = [
        item
        for item in narrow
        if item["bbox"][3] < upper
        and item not in ordered
    ]
    columns = _cluster_columns(lower_band, page_width)
    report = _assign_column_labels(columns)
    column_counts.append(len(columns))
    if columns:
        band_reports.append(report)
    for column in columns:
        ordered.extend(sorted(column, key=lambda item: -item["bbox"][3]))
    seen: set[str] = set()
    clean: list[dict[str, Any]] = []
    for item in [*ordered, *header_footer]:
        if item["block_id"] in seen:
            continue
        seen.add(item["block_id"])
        clean.append(item)
    max_columns = max(column_counts or [1])
    if max_columns <= 1:
        layout_name = "single_column"
    elif max_columns == 2:
        layout_name = "two_column" if len(set(column_counts)) == 1 else "mixed"
    elif max_columns == 3:
        layout_name = "three_column"
    else:
        layout_name = "multi_column"
    all_column_bounds = [
        bound
        for report in band_reports
        for bound in report.get("column_bounds", [])
    ]
    layout_info = {
        "detected_column_count": max_columns,
        "band_count": len(band_reports),
        "bands": band_reports,
        "left_margin": round(
            min((item["bbox"][0] for item in body), default=0.0),
            2,
        ),
        "right_margin_ratio": round(
            (
                page_width - max(
                    (item["bbox"][2] for item in body),
                    default=page_width,
                )
            )
            / max(1.0, page_width),
            4,
        ),
        "minimum_gutter": min(
            (
                gutter
                for report in band_reports
                for gutter in report.get("gutters", [])
            ),
            default=None,
        ),
        "column_bounds": all_column_bounds,
        "full_span_block_ids": [
            item["block_id"] for item in full
        ],
        "estimated_geometry_block_count": sum(
            1 for item in body if item.get("bbox_estimated")
        ),
        "column_detection_method": "x_origin_gap_with_full_span_barriers",
    }
    return clean, layout_name, layout_info


def _order_page_elements(
    elements: list[dict[str, Any]],
    page_width: float,
) -> tuple[list[dict[str, Any]], str, dict[str, Any]]:
    backgrounds = [
        block for block in elements if block.get("is_scan_background")
    ]
    orderable = [
        block for block in elements if not block.get("is_scan_background")
    ]
    ordered, layout_name, layout_info = _order_elements(
        orderable,
        page_width,
    )
    return [*ordered, *backgrounds], layout_name, layout_info


def _is_standalone_line(text: str) -> bool:
    clean = re.sub(r"\s+", " ", text).strip()
    return bool(
        clean
        and (
            CAPTION_RE.match(clean)
            or TABLE_NOTE_RE.match(clean)
            or REFERENCE_ITEM_RE.match(clean)
            or SECTION_RE.match(clean)
            or _heading_kind(clean) is not None
        )
    )


def _merge_adjacent_text(lines: list[_Line]) -> list[_Line]:
    merged: list[_Line] = []
    for line in sorted(lines, key=lambda item: -item.bbox[3]):
        if not merged:
            merged.append(
                _Line(
                    line.text,
                    list(line.bbox),
                    line.font_size,
                    line.parts,
                    line.bbox_estimated,
                )
            )
            continue
        previous = merged[-1]
        same_column = abs(previous.bbox[0] - line.bbox[0]) <= 16
        gap = previous.bbox[1] - line.bbox[3]
        same_typography = (
            abs(previous.font_size - line.font_size)
            <= max(1.0, line.font_size * 0.15)
        )
        mergeable_text = (
            not _is_standalone_line(previous.text)
            and not _is_standalone_line(line.text)
        )
        if (
            same_column
            and same_typography
            and mergeable_text
            and -3 <= gap <= max(18, line.font_size * 1.5)
        ):
            previous.text = f"{previous.text} {line.text}".strip()
            previous.bbox = _union_bbox([previous.bbox, line.bbox])
            previous.parts.extend(line.parts)
            previous.bbox_estimated = (
                previous.bbox_estimated or line.bbox_estimated
            )
        else:
            merged.append(
                _Line(
                    line.text,
                    list(line.bbox),
                    line.font_size,
                    line.parts,
                    line.bbox_estimated,
                )
            )
    return merged


def _associate_captions(blocks: list[dict[str, Any]], page_width: float) -> None:
    captions = [item for item in blocks if item.get("type") == "caption"]
    for visual in blocks:
        if visual.get("type") not in {"image", "table"}:
            continue
        candidates = [
            caption
            for caption in captions
            if abs(_bbox_center(caption["bbox"])[0] - _bbox_center(visual["bbox"])[0])
            <= page_width * 0.3
        ]
        if not candidates:
            continue
        matched = sorted(
            (
                (
                    min(
                        abs(caption["bbox"][1] - visual["bbox"][3]),
                        abs(visual["bbox"][1] - caption["bbox"][3]),
                    ),
                    caption,
                )
                for caption in candidates
            ),
            key=lambda item: item[0],
        )
        linked = [
            caption for distance, caption in matched if distance <= 140
        ]
        if not linked:
            continue
        primary = next(
            (
                caption
                for caption in linked
                if caption.get("caption_kind") != "note"
            ),
            linked[0],
        )
        visual["caption_block_id"] = primary["block_id"]
        visual["caption_block_ids"] = [
            caption["block_id"] for caption in linked
        ]
        visual["caption_text"] = primary.get("text", "")
        visual["caption_number"] = primary.get("caption_number")
        visual["caption_kind"] = primary.get("caption_kind")
        for caption in linked:
            caption["target_block_id"] = visual["block_id"]
            caption["caption_for"] = visual.get("type")
        if visual.get("type") == "table":
            visual["title"] = primary.get("text", "")
            visual["table_number"] = primary.get("caption_number")
            visual["table_notes"] = [
                caption.get("text", "")
                for caption in linked
                if caption.get("caption_kind") == "note"
            ]


def _decorate_block(
    block: dict[str, Any],
    *,
    page_width: float,
) -> dict[str, Any]:
    block_type = block.get("type")
    if block_type == "table":
        rows = block.get("rows") or []
        block["n_rows"] = len(rows)
        block["n_cols"] = max((len(row) for row in rows), default=0)
        block["header"] = rows[0] if rows else []
        block["cells"] = [
            {
                "row": row_index,
                "column": column_index,
                "text": str(cell or ""),
                "row_span": 1,
                "column_span": 1,
            }
            for row_index, row in enumerate(rows)
            for column_index, cell in enumerate(row)
        ]
        block["header_cells"] = [
            cell for cell in block["cells"] if cell["row"] == 0
        ]
        block["html"] = _table_html(rows)
        block["merged_cells"] = block.get("merged_cells") or [
            span
            for span in block.get("cell_spans", [])
            if span.get("merged_columns")
        ]
        block["confidence"] = block.get("confidence", 0.84)
        block["source"] = block.get("source", "table_detector")
        block["needs_review"] = (
            block["n_rows"] == 0 or block["n_cols"] == 0
        )
    elif block_type == "caption":
        block.update(_caption_metadata(str(block.get("text", ""))))
        block["confidence"] = block.get("confidence", 0.9)
    elif block_type == "equation":
        block.update(_formula_features(str(block.get("text", "")), block["bbox"]))
        block["source"] = block.get("source", "text_layer")
        block.setdefault("source_image_available", False)
        block["needs_review"] = (
            not bool(block.get("raw_structure"))
            or not block["source_image_available"]
        )
    elif block_type in {"image", "header", "footer", "page_number"}:
        block["confidence"] = block.get(
            "confidence",
            0.99 if block_type == "image" else 0.86,
        )
        if block_type == "image":
            block.setdefault("is_decorative", False)
            block.setdefault(
                "image_role",
                "background_or_logo"
                if block["is_decorative"]
                else "figure_candidate",
            )
    elif block_type == "unknown":
        block["confidence"] = min(float(block.get("confidence", 0.4)), 0.4)
        block["needs_review"] = True
    else:
        formula_features = _formula_features(
            str(block.get("text", "")),
            block["bbox"],
        )
        if formula_features["inline_formulas"]:
            block["inline_formulas"] = formula_features["inline_formulas"]
            block["inline_formula_symbols"] = formula_features["symbols"]
        block["needs_review"] = bool(block.get("needs_review", False))
    width_ratio = _bbox_width(block["bbox"]) / max(1.0, page_width)
    block["width_ratio"] = round(width_ratio, 4)
    if width_ratio >= 0.65:
        block["column"] = "full"
    return block


def _page_text(blocks: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for block in blocks:
        if block.get("is_scan_background"):
            continue
        block_type = block.get("type")
        if block_type in {"header", "footer"}:
            continue
        if block_type == "table":
            rows = block.get("rows", [])
            text = "\n".join(
                " | ".join(str(cell).strip() for cell in row)
                for row in rows
            )
        elif block_type == "image":
            text = f"⟦IMAGE:{block.get('asset_id', '')}⟧"
        elif block_type in {"equation", "formula"}:
            raw = str(block.get("text", "")).strip()
            text = raw if raw.startswith("$$") else f"$$ {raw} $$"
        else:
            text = str(block.get("text", "")).strip()
        if text:
            parts.append(text)
    return "\n\n".join(parts)


def _page_quality_report(page: dict[str, Any]) -> dict[str, Any]:
    blocks = [
        block
        for block in page.get("blocks", [])
        if block.get("type") != "unknown" or block.get("text")
    ]
    counts: dict[str, int] = {}
    for block in blocks:
        block_type = str(block.get("type") or "unknown")
        counts[block_type] = counts.get(block_type, 0) + 1
    text_chars = sum(
        len(str(block.get("text", "")).strip())
        for block in blocks
        if block.get("type")
        not in {"image", "table", "equation", "header", "footer", "page_number"}
    )
    confidences = [
        float(block.get("confidence", 1.0))
        for block in blocks
        if block.get("confidence") is not None
    ]
    low_confidence = [
        block["block_id"]
        for block in blocks
        if (
            block.get("confidence") is not None
            and float(block["confidence"]) < OCR_LOW_CONFIDENCE / 100
        )
        or block.get("needs_review")
    ]
    reading_order_anomaly = False
    completed_columns: set[str] = set()
    previous_column = None
    ordered_blocks = sorted(
        blocks,
        key=lambda item: int(item.get("reading_order") or 0),
    )
    for block in ordered_blocks:
        column = block.get("column")
        if column in {None, "full"}:
            completed_columns.clear()
            previous_column = None
            continue
        if previous_column and column != previous_column:
            completed_columns.add(previous_column)
            if column in completed_columns:
                reading_order_anomaly = True
        previous_column = column
    orphan_captions = [
        block
        for block in blocks
        if block.get("type") == "caption"
        and not block.get("target_block_id")
    ]
    equation_without_source = [
        block
        for block in blocks
        if block.get("type") == "equation"
        and not block.get("source_image_available")
        and not block.get("raw_structure")
    ]
    unresolved_images = [
        block
        for block in blocks
        if block.get("type") == "image"
        and (
            block.get("position_status") == "unavailable"
            or (
                block.get("bbox_estimated")
                and block.get("source") == "text_layer"
            )
        )
    ]
    ocr = page.get("ocr", {})
    scan_candidate = bool(page.get("scan_candidate"))
    missing_content = bool(
        any(
            block.get("source") in {"ocr_unavailable", "ocr"}
            and block.get("needs_review")
            for block in blocks
        )
        or (
            scan_candidate
            and
            text_chars < 40
            and ocr.get("status") not in {"recognized", "not_required"}
            and counts.get("image", 0) > 0
        )
    )
    issues: list[str] = []
    if page.get("parse_failed"):
        issues.append("page_parser_failed")
    if not blocks:
        issues.append("page_has_no_blocks")
    if missing_content:
        issues.append("page_content_missing")
    if low_confidence:
        issues.append("low_confidence_blocks")
    if scan_candidate and ocr.get("status") != "recognized":
        issues.extend(
            f"text_layer:{issue}"
            for issue in page.get("text_layer", {}).get("issues", [])
            if issue != "text_layer_sparse_for_scanned_page"
        )
    for caption in orphan_captions:
        kind = caption.get("caption_kind")
        if kind in {"figure", "table"}:
            issues.append(f"orphan_{kind}_caption")
    if equation_without_source:
        issues.append("equation_requires_source_verification")
    if unresolved_images:
        issues.append("image_position_requires_original_page")
    if reading_order_anomaly:
        issues.append("reading_order_anomaly")
    quality_status = (
        "failed"
        if not blocks or missing_content or page.get("parse_failed")
        else "warning"
        if issues
        else "good"
    )
    return {
        "status": quality_status,
        "block_count": len(blocks),
        "text_block_count": sum(
            counts.get(block_type, 0)
            for block_type in (
                "paragraph",
                "heading",
                "list",
                "reference",
                "caption",
            )
        ),
        "image_count": counts.get("image", 0),
        "table_count": counts.get("table", 0),
        "equation_count": counts.get("equation", 0),
        "ocr_executed": bool(ocr.get("executed")),
        "low_confidence_blocks": low_confidence,
        "missing_content": missing_content,
        "reading_order_anomaly": reading_order_anomaly,
        "issues": issues,
        "average_confidence": (
            round(sum(confidences) / len(confidences), 4)
            if confidences
            else 0.0
        ),
        "requires_reparse": quality_status != "good",
    }


def _document_quality_report(pages: list[dict[str, Any]]) -> dict[str, Any]:
    reports = [page.get("quality", {}) for page in pages]
    statuses = [report.get("status") for report in reports]
    pages_needing_reparse = [
        page["page_number"]
        for page in pages
        if page.get("quality", {}).get("requires_reparse")
    ]
    if "failed" in statuses:
        status = "failed"
    elif "warning" in statuses:
        status = "warning"
    else:
        status = "good"
    return {
        "status": status,
        "page_count": len(pages),
        "good_pages": statuses.count("good"),
        "warning_pages": statuses.count("warning"),
        "failed_pages": statuses.count("failed"),
        "pages_requiring_reparse": pages_needing_reparse,
        "issues": [
            {
                "page_number": page["page_number"],
                "issue_codes": page.get("quality", {}).get("issues", []),
            }
            for page in pages
            if page.get("quality", {}).get("issues")
        ],
    }


def _mark_repeated_marginalia(pages: list[dict[str, Any]]) -> None:
    occurrences: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for page in pages:
        for block in page.get("blocks", []):
            if block.get("type") not in {"header", "footer"}:
                continue
            key = (
                str(block.get("type")),
                " ".join(str(block.get("text", "")).casefold().split()),
            )
            occurrences.setdefault(key, []).append(block)
    for (_block_type, text), blocks in occurrences.items():
        if not text or len(blocks) < 2:
            continue
        for block in blocks:
            block["repeated_marginalia"] = True
            block["confidence"] = max(
                float(block.get("confidence", 0.8)),
                0.93,
            )


def _mark_repeated_decorative_images(pages: list[dict[str, Any]]) -> None:
    occurrences: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    for page in pages:
        for block in page.get("blocks", []):
            asset_id = block.get("asset_id")
            if block.get("type") == "image" and asset_id:
                occurrences.setdefault(asset_id, []).append((page, block))
    for asset_id, items in occurrences.items():
        del asset_id
        page_count = len({page["page_number"] for page, _block in items})
        if page_count < 3:
            continue
        for page, block in items:
            page_height = float(page.get("page_height") or 0)
            bbox = block.get("bbox") or [0, 0, 0, 0]
            near_margin = (
                page_height > 0
                and (
                    bbox[3] <= page_height * 0.12
                    or bbox[1] >= page_height * 0.88
                )
            )
            if near_margin:
                block["is_decorative"] = True
                block["image_role"] = "background_or_logo"


IMAGE_FILTER_VERSION = "phase9-image-filter-v1"
DECORATIVE_IMAGE_ROLES = frozenset(
    {
        "logo",
        "header_decoration",
        "footer_decoration",
        "watermark",
        "page_background",
    }
)


def _academic_image_role(text: str) -> str:
    value = text.casefold()
    if any(
        term in value
        for term in (
            "circuit",
            "schematic",
            "transistor",
            "电路",
            "器件连接",
        )
    ):
        return "circuit_diagram"
    if any(
        term in value
        for term in (
            "micrograph",
            "microscopy",
            " sem ",
            " tem ",
            "显微",
            "电镜",
        )
    ):
        return "micrograph"
    if any(
        term in value
        for term in (
            "chip",
            "cross-section",
            "wafer",
            "芯片",
            "截面",
        )
    ):
        return "chip_structure"
    if any(
        term in value
        for term in (
            "chart",
            "plot",
            "curve",
            "bar graph",
            "scatter",
            "accuracy",
            "loss",
            "曲线",
            "柱状图",
            "实验结果",
        )
    ):
        return "chart"
    if any(
        term in value
        for term in (
            "architecture",
            "framework",
            "flowchart",
            "flow chart",
            "pipeline",
            "algorithm",
            "架构",
            "流程",
            "算法",
        )
    ):
        return "diagram"
    return "figure"


def classify_document_images(
    pages: list[dict[str, Any]],
    *,
    assets_by_id: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Classify visible academic images while preserving all source assets."""

    occurrences: dict[str, set[int]] = {}
    for page in pages:
        page_number = int(page.get("page_number") or 1)
        for block in page.get("blocks", []):
            if block.get("type") != "image":
                continue
            asset_id = str(block.get("asset_id") or "")
            if asset_id:
                occurrences.setdefault(asset_id, set()).add(page_number)

    total = 0
    visible = 0
    filtered = 0
    by_role: dict[str, int] = {}
    for page in pages:
        page_width = float(page.get("page_width") or page.get("width") or 0)
        page_height = float(page.get("page_height") or page.get("height") or 0)
        page_area = max(1.0, page_width * page_height)
        page_text_blocks = [
            str(block.get("text") or "")
            for block in page.get("blocks", [])
            if block.get("type")
            in {"paragraph", "heading", "list", "caption", "reference"}
        ]
        for block in page.get("blocks", []):
            block_type = block.get("type")
            if block_type == "table":
                for cell_image in block.get("cell_images", []):
                    total += 1
                    visible += 1
                    cell_image["image_role"] = "table_image"
                    cell_image["is_decorative"] = False
                    cell_image["visible_in_reading"] = True
                    cell_image["should_analyze_vision"] = True
                    cell_image["image_filter_version"] = IMAGE_FILTER_VERSION
                    by_role["table_image"] = by_role.get("table_image", 0) + 1
                continue
            if block_type != "image":
                continue

            total += 1
            asset_id = str(block.get("asset_id") or "")
            asset = (assets_by_id or {}).get(asset_id, {})
            bbox = [
                float(value)
                for value in (block.get("bbox") or [0, 0, 0, 0])[:4]
            ]
            geometry_available = (
                page_width >= 10
                and page_height >= 10
                and len(bbox) == 4
                and bbox[2] > bbox[0]
                and bbox[3] > bbox[1]
            )
            width = max(0.0, bbox[2] - bbox[0])
            height = max(0.0, bbox[3] - bbox[1])
            coverage = width * height / page_area if geometry_available else 0.0
            aspect = (
                max(width, height) / max(1.0, min(width, height))
                if geometry_available
                else 0.0
            )
            near_header = (
                geometry_available and bbox[1] >= page_height * 0.88
            )
            near_footer = (
                geometry_available and bbox[3] <= page_height * 0.12
            )
            near_margin = near_header or near_footer

            caption = str(
                block.get("caption")
                or block.get("caption_text")
                or ""
            ).strip()
            related = " ".join(
                value
                for value in (
                    caption,
                    str(block.get("related_text") or ""),
                    str(block.get("nearby_before_text") or ""),
                    str(block.get("nearby_after_text") or ""),
                    str(asset.get("caption") or ""),
                )
                if value
            )
            references = block.get("text_references") or []
            has_generic_reference = bool(
                re.search(r"\b(?:figure|fig\.?)\b|图", related, re.I)
            )
            direct_academic_signal = bool(
                block.get("figure_number")
                or caption
                or references
                or float(block.get("caption_match_score") or 0) >= 0.6
            )
            academic_signal = bool(
                direct_academic_signal
                or (has_generic_reference and not near_margin)
            )
            asset_width = int(asset.get("width") or 0)
            asset_height = int(asset.get("height") or 0)
            small_asset = (
                asset_width > 0
                and asset_height > 0
                and (
                    asset_width < 64
                    or asset_height < 64
                    or asset_width * asset_height < 4_096
                )
            )
            repeated_pages = len(occurrences.get(asset_id, set()))
            current_role = str(block.get("image_role") or "")
            role_hint = str(asset.get("image_role") or "unknown")
            page_scan = bool(
                block.get("is_scan_background")
                or current_role == "page_scan"
                or role_hint == "page_background"
                or coverage >= 0.82
            )

            reason = ""
            role = "unknown"
            if page_scan:
                role = "page_background"
                reason = "full_page_or_scan_background"
            elif repeated_pages >= 3 and not direct_academic_signal:
                role = "watermark" if coverage >= 0.015 else "logo"
                reason = "repeated_across_pages_without_academic_evidence"
            elif academic_signal:
                role = _academic_image_role(related)
            elif near_margin and (
                small_asset
                or coverage < 0.012
                or aspect > 8
                or repeated_pages >= 2
            ):
                role = (
                    "header_decoration"
                    if near_header
                    else "footer_decoration"
                )
                if coverage >= 0.08:
                    role = "watermark"
                reason = "margin_decoration_without_academic_evidence"
            elif aspect > 14 and coverage < 0.025:
                role = "header_decoration" if near_header else "footer_decoration"
                reason = "line_like_decoration"
            elif (
                str(asset.get("image_role") or "") == "page_background"
                or (block.get("is_decorative") and not academic_signal)
            ):
                role = "page_background"
                reason = "uniform_or_background_asset"
            elif small_asset and near_margin:
                role = "logo"
                reason = "small_margin_asset"
            else:
                role = _academic_image_role(related) if related else "unknown"

            decorative = role in DECORATIVE_IMAGE_ROLES
            block["image_role"] = role
            block["is_decorative"] = decorative
            block["visible_in_reading"] = not decorative
            block["should_analyze_vision"] = not decorative
            block["image_filter_version"] = IMAGE_FILTER_VERSION
            block["image_filter_reason"] = reason
            block["image_page_coverage"] = round(coverage, 5)
            block["repeated_page_count"] = repeated_pages
            if asset:
                asset["is_decorative"] = decorative
                asset["image_role"] = role
                asset["visible_in_reading"] = not decorative
            by_role[role] = by_role.get(role, 0) + 1
            if decorative:
                filtered += 1
            else:
                visible += 1

    summary = {
        "version": IMAGE_FILTER_VERSION,
        "total_image_count": total,
        "visible_image_count": visible,
        "filtered_image_count": filtered,
        "role_counts": dict(sorted(by_role.items())),
        "policy": (
            "High-confidence page backgrounds, repeated margin assets, logos, "
            "watermarks and line decorations are hidden from reading flow; "
            "ambiguous images remain visible."
        ),
    }
    return summary


def _parse_subfigures(caption: str) -> list[dict[str, Any]]:
    matches = list(
        re.finditer(
            r"(?:^|\s)\(([a-zA-Z])\)\s*([^()]*?)(?=\s\([a-zA-Z]\)|$)",
            caption,
        )
    )
    return [
        {
            "label": match.group(1).lower(),
            "caption": match.group(2).strip(),
        }
        for match in matches
        if match.group(2).strip()
    ]


def _enrich_figure_relationships(pages: list[dict[str, Any]]) -> None:
    for page in pages:
        blocks = sorted(
            page.get("blocks", []),
            key=lambda block: int(block.get("reading_order") or 0),
        )
        by_id = {block["block_id"]: block for block in blocks}
        text_blocks = [
            block
            for block in blocks
            if block.get("type")
            in {"paragraph", "heading", "list", "reference"}
        ]
        for index, block in enumerate(blocks):
            if block.get("type") != "image":
                continue
            caption = by_id.get(block.get("caption_block_id"))
            figure_number = None
            if caption is not None:
                number = caption.get("caption_number")
                if number and caption.get("caption_kind") == "figure":
                    caption_text = str(caption.get("text", "")).lstrip()
                    figure_number = (
                        f"图 {number}"
                        if caption_text.startswith("图")
                        else f"Figure {number}"
                    )
                    block["caption"] = caption.get("text", "")
                    block["figure_number"] = figure_number
                    block["caption_position"] = (
                        "below"
                        if caption["bbox"][3] <= block["bbox"][3]
                        else "above"
                        if caption["bbox"][1] >= block["bbox"][1]
                        else "overlapping"
                    )
                    subfigures = _parse_subfigures(
                        str(caption.get("text", ""))
                    )
                    if subfigures:
                        block["subfigures"] = subfigures
            previous_text = next(
                (
                    candidate
                    for candidate in reversed(blocks[:index])
                    if candidate in text_blocks
                ),
                None,
            )
            next_text = next(
                (
                    candidate
                    for candidate in blocks[index + 1 :]
                    if candidate in text_blocks
                ),
                None,
            )
            block["nearby_before_text"] = (
                previous_text.get("text", "")[:800]
                if previous_text
                else ""
            )
            block["nearby_after_text"] = (
                next_text.get("text", "")[:800]
                if next_text
                else ""
            )
            references = []
            if figure_number:
                number = figure_number.split()[-1]
                reference_pattern = re.compile(
                    rf"(?:\b(?:figure|fig\.?)|图)\s*{re.escape(number)}\b",
                    re.I,
                )
                for text_block in text_blocks:
                    text = str(text_block.get("text", ""))
                    if reference_pattern.search(text):
                        references.append(
                            {
                                "block_id": text_block["block_id"],
                                "quote": text[:600],
                            }
                        )
            block["text_references"] = references
            block["related_text"] = (
                " ".join(
                    item
                    for item in (
                        block.get("nearby_before_text"),
                        *[
                            reference.get("quote", "")
                            for reference in references[:2]
                        ],
                    )
                    if item
                )[:1600]
            )
            block["caption_match_score"] = (
                1.0
                if caption is not None and figure_number
                else 0.65
                if caption is not None
                else 0.2
            )
        grouped: dict[str, list[dict[str, Any]]] = {}
        for block in blocks:
            if block.get("type") == "image" and block.get("figure_number"):
                grouped.setdefault(
                    str(block["figure_number"]),
                    [],
                ).append(block)
        for figure_number, group in grouped.items():
            group_id = (
                f"p{page['page_number']}_"
                f"{figure_number.casefold().replace(' ', '_')}"
            )
            for panel_index, block in enumerate(group, start=1):
                block["figure_group_id"] = group_id
                block["parent_figure_id"] = group_id
                block["figure_panel_index"] = panel_index
                panel_match = re.match(
                    r"^\s*\(([a-zA-Z])\)",
                    str(block.get("caption", "")),
                )
                if panel_match:
                    block["subfigure_label"] = (
                        panel_match.group(1).lower()
                    )


def _table_from_lines(
    lines: list[_Line],
    page_number: int,
    next_index: int,
    page_width: float,
) -> tuple[list[dict[str, Any]], list[_Line], int]:
    tables: list[dict[str, Any]] = []
    remaining: list[_Line] = []
    row_units: list[tuple[_Line, list[_Line]]] = []
    for line in sorted(lines, key=lambda item: -item.bbox[3]):
        if (
            row_units
            and abs(row_units[-1][0].bbox[3] - line.bbox[3])
            <= max(2.0, line.font_size * 0.35)
        ):
            row_line, source_lines = row_units[-1]
            row_line.parts.extend(line.parts)
            row_line.parts.sort(key=lambda part: part[1][0])
            row_line.bbox = _union_bbox([row_line.bbox, line.bbox])
            row_line.text = " ".join(
                part[0] for part in row_line.parts
            ).strip()
            source_lines.append(line)
        else:
            row_units.append(
                (
                    _Line(
                        line.text,
                        list(line.bbox),
                        line.font_size,
                        list(line.parts),
                        line.bbox_estimated,
                    ),
                    [line],
                )
            )

    run: list[tuple[_Line, list[_Line]]] = []

    def flush() -> None:
        nonlocal run, next_index
        if not run:
            return
        cells = [
            str(part[0]).strip()
            for row_line, _source_lines in run
            for part in row_line.parts
        ]
        header_terms = {
            "model",
            "accuracy",
            "latency",
            "precision",
            "recall",
            "f1",
            "结果",
            "模型",
            "指标",
        }
        has_numeric_cell = any(
            re.fullmatch(
                r"[-+]?\s*\d+(?:\.\d+)?%?|[-+]?\d*\.\d+",
                cell,
            )
            for cell in cells
        )
        has_header_cell = any(
            cell.casefold() in header_terms for cell in cells
        )
        if (
            len(run) >= 2
            and min(len(row_line.parts) for row_line, _lines in run) >= 2
            and (has_numeric_cell or has_header_cell)
        ):
            rows = [
                [
                    str(part[0]).strip()
                    for part in sorted(
                        row_line.parts,
                        key=lambda value: value[1][0],
                    )
                ]
                for row_line, _source_lines in run
            ]
            tables.append(
                _block(
                    page_number,
                    next_index,
                    "table",
                    _union_bbox(
                        row_line.bbox for row_line, _lines in run
                    ),
                    rows=rows,
                    text="\n".join(" | ".join(row) for row in rows),
                )
            )
            next_index += 1
        else:
            for _row_line, source_lines in run:
                remaining.extend(source_lines)
        run = []

    for row_line, source_lines in row_units:
        sorted_parts = sorted(
            row_line.parts,
            key=lambda value: value[1][0],
        )
        if (
            len(sorted_parts) >= 2
            and all(len(piece.strip()) <= 32 for piece, _box in sorted_parts)
        ):
            run.append((row_line, source_lines))
        else:
            flush()
            remaining.extend(source_lines)
    flush()
    return tables, remaining, next_index


def _explode_wide_line_parts(
    lines: list[_Line],
    page_width: float,
) -> list[_Line]:
    result: list[_Line] = []
    split_gap = page_width * 0.10
    for line in lines:
        parts = sorted(line.parts, key=lambda item: item[1][0])
        groups: list[list[tuple[str, list[float]]]] = []
        for part in parts:
            if (
                groups
                and part[1][0] - groups[-1][-1][1][2] <= split_gap
            ):
                groups[-1].append(part)
            else:
                groups.append([part])
        if len(groups) <= 1:
            result.append(line)
            continue
        for group in groups:
            result.append(
                _Line(
                    " ".join(piece for piece, _box in group).strip(),
                    _union_bbox(box for _piece, box in group),
                    line.font_size,
                    group,
                    line.bbox_estimated,
                )
            )
    return result


def _estimate_pypdf_text_width(
    text: str,
    font_size: float,
    font_dict: dict[str, Any] | None,
    transform: list[float] | tuple[float, ...],
) -> float:
    horizontal_scale = max(
        0.2,
        math.hypot(float(transform[0]), float(transform[1])),
    )
    base_font = str((font_dict or {}).get("/BaseFont", "")).lstrip("/")
    base_font = base_font.split("+", 1)[-1]
    normalized = base_font.casefold().replace(" ", "")
    mapped_font = ""
    if "courier" in normalized or "mono" in normalized:
        mapped_font = "Courier-Bold" if "bold" in normalized else "Courier"
    elif "times" in normalized or "serif" in normalized or "roman" in normalized:
        mapped_font = "Times-Bold" if "bold" in normalized else "Times-Roman"
    elif any(
        token in normalized
        for token in ("helvetica", "arial", "sans", "liberationsans")
    ):
        mapped_font = "Helvetica-Bold" if "bold" in normalized else "Helvetica"
    if mapped_font:
        try:
            from reportlab.pdfbase.pdfmetrics import stringWidth

            measured = float(stringWidth(text, mapped_font, font_size))
            if measured > 0:
                return measured * horizontal_scale
        except (ImportError, KeyError, ValueError):
            pass
    fallback_units = 0.0
    for char in text:
        if char.isspace():
            fallback_units += 0.28
        elif char in "ilI|.,:;'`!":
            fallback_units += 0.3
        elif char in "mwMW@%":
            fallback_units += 0.9
        elif "\u3400" <= char <= "\u9fff":
            fallback_units += 1.0
        else:
            fallback_units += 0.56
    return max(font_size, fallback_units * font_size) * horizontal_scale


def _pdf_lines_pypdf(
    page: Any,
) -> tuple[list[_Line], float, float, dict[str, Any]]:
    raw: list[_Line] = []
    geometry = _pdf_page_geometry_pypdf(page)
    width = float(geometry["page_width"])
    height = float(geometry["page_height"])
    segment_start_gap = max(24.0, width * 0.08)

    def visitor(
        text: str,
        cm: list[float],
        tm: list[float],
        _font_dict: dict,
        font_size: float,
    ) -> None:
        clean = text.replace("\x00", "").strip()
        if not clean:
            return
        x = float(cm[4] + tm[4])
        y = float(cm[5] + tm[5])
        size = max(4.0, float(font_size or 10))
        estimated_width = _estimate_pypdf_text_width(
            clean,
            size,
            _font_dict,
            cm,
        )
        raw.append(
            _Line(
                clean,
                [x, y, x + estimated_width, y + size],
                size,
                [(clean, [x, y, x + estimated_width, y + size])],
                True,
            )
        )

    page.extract_text(visitor_text=visitor)
    grouped: list[_Line] = []
    for segment in sorted(raw, key=lambda item: (-item.bbox[1], item.bbox[0])):
        target: _Line | None = None
        tolerance = max(2.0, segment.font_size * 0.4)
        for candidate in reversed(grouped[-20:]):
            if candidate.bbox[1] < segment.bbox[1] - tolerance:
                break
            if abs(candidate.bbox[1] - segment.bbox[1]) > tolerance:
                continue
            previous_start = (
                candidate.parts[-1][1][0]
                if candidate.parts
                else candidate.bbox[0]
            )
            if 0 <= segment.bbox[0] - previous_start <= segment_start_gap:
                target = candidate
                break
        if target is not None:
            line = target
            line.parts.append(segment.parts[0])
            line.parts.sort(key=lambda item: item[1][0])
            pieces: list[str] = []
            previous_right = line.parts[0][1][2]
            for piece, box in line.parts:
                gap = box[0] - previous_right
                separator = "  " if gap > max(18, segment.font_size * 1.6) else " "
                pieces.append(f"{separator}{piece}" if pieces else piece)
                previous_right = max(previous_right, box[2])
            line.text = "".join(pieces).strip()
            line.bbox = _union_bbox(part[1] for part in line.parts)
            line.font_size = max(line.font_size, segment.font_size)
        else:
            grouped.append(segment)
    for line in grouped:
        original_parts = list(line.parts)
        line.bbox = _canonical_pdf_box(
            line.bbox,
            source_width=float(geometry["source_width"]),
            source_height=float(geometry["source_height"]),
            crop_left=float(geometry["crop_left"]),
            crop_bottom=float(geometry["crop_bottom"]),
            rotation=int(geometry["rotation"]),
        )
        line.parts = [
            (
                text,
                _canonical_pdf_box(
                    box,
                    source_width=float(geometry["source_width"]),
                    source_height=float(geometry["source_height"]),
                    crop_left=float(geometry["crop_left"]),
                    crop_bottom=float(geometry["crop_bottom"]),
                    rotation=int(geometry["rotation"]),
                ),
            )
            for text, box in original_parts
        ]
    return grouped, width, height, geometry


def _multiply_matrix(left: list[float], right: list[float]) -> list[float]:
    a1, b1, c1, d1, e1, f1 = left
    a2, b2, c2, d2, e2, f2 = right
    return [
        a1 * a2 + b1 * c2,
        a1 * b2 + b1 * d2,
        c1 * a2 + d1 * c2,
        c1 * b2 + d1 * d2,
        e1 * a2 + f1 * c2 + e2,
        e1 * b2 + f1 * d2 + f2,
    ]


def _pdf_image_placements(
    reader: Any,
    page: Any,
) -> dict[str, list[list[float]]]:
    placements: dict[str, list[list[float]]] = {}
    try:
        from pypdf.generic import ContentStream
    except Exception:
        return placements

    active_forms: set[int] = set()

    def transformed_box(matrix: list[float]) -> list[float]:
        points = []
        for px, py in ((0, 0), (1, 0), (0, 1), (1, 1)):
            points.append(
                (
                    px * matrix[0] + py * matrix[2] + matrix[4],
                    px * matrix[1] + py * matrix[3] + matrix[5],
                )
            )
        return [
            round(min(point[0] for point in points), 3),
            round(min(point[1] for point in points), 3),
            round(max(point[0] for point in points), 3),
            round(max(point[1] for point in points), 3),
        ]

    def walk(
        resources_obj: Any,
        content: Any,
        parent_matrix: list[float],
        depth: int,
    ) -> None:
        if depth > 8 or resources_obj is None:
            return
        resources = resources_obj.get_object()
        xobjects = resources.get("/XObject")
        if not xobjects:
            return
        xobjects = xobjects.get_object()
        try:
            stream = ContentStream(content, reader)
        except Exception:
            return
        matrix = list(parent_matrix)
        stack: list[list[float]] = []
        for operands, operator in stream.operations:
            if operator == b"q":
                stack.append(list(matrix))
            elif operator == b"Q" and stack:
                matrix = stack.pop()
            elif operator == b"cm" and len(operands) >= 6:
                numbers = [float(value) for value in operands[:6]]
                matrix = _multiply_matrix(matrix, numbers)
            elif operator == b"Do" and operands:
                name = str(operands[0]).lstrip("/")
                reference = xobjects.get(f"/{name}")
                if reference is None:
                    continue
                xobject = reference.get_object()
                subtype = str(xobject.get("/Subtype", ""))
                if subtype == "/Image":
                    placements.setdefault(name, []).append(
                        transformed_box(matrix)
                    )
                    continue
                if subtype != "/Form":
                    continue
                marker = id(xobject)
                if marker in active_forms:
                    continue
                active_forms.add(marker)
                form_matrix = [
                    float(value)
                    for value in xobject.get(
                        "/Matrix",
                        [1.0, 0.0, 0.0, 1.0, 0.0, 0.0],
                    )
                ]
                walk(
                    xobject.get("/Resources") or resources,
                    xobject,
                    _multiply_matrix(matrix, form_matrix),
                    depth + 1,
                )
                active_forms.remove(marker)

    walk(
        page.get("/Resources"),
        page.get_contents(),
        [1.0, 0.0, 0.0, 1.0, 0.0, 0.0],
        0,
    )
    return placements


def _estimate_deskew_angle(image: Any) -> float:
    from PIL import Image

    sample = image.convert("L")
    sample.thumbnail((360, 360))
    width, height = sample.size
    best_angle = 0.0
    best_score = float("-inf")
    for angle in (-4.0, -3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.0):
        rotated = sample.rotate(
            angle,
            resample=Image.Resampling.BILINEAR,
            expand=False,
            fillcolor=255,
        )
        pixels = rotated.load()
        row_sums = [0] * height
        for y in range(height):
            total = 0
            for x in range(width):
                if pixels[x, y] < 180:
                    total += 1
            row_sums[y] = total
        mean = sum(row_sums) / max(1, len(row_sums))
        score = sum((value - mean) ** 2 for value in row_sums)
        if score > best_score:
            best_score = score
            best_angle = angle
    return best_angle


def _prepare_ocr_image(image_bytes: bytes) -> tuple[bytes, dict[str, Any]]:
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps

    with Image.open(io.BytesIO(image_bytes)) as source:
        original_size = list(source.size)
        image = ImageOps.exif_transpose(source).convert("L")
    image = ImageOps.autocontrast(image, cutoff=1)
    upscaled = False
    if image.width < 1600:
        ratio = 1600 / max(1, image.width)
        image = image.resize(
            (1600, max(1, round(image.height * ratio))),
            Image.Resampling.LANCZOS,
        )
        upscaled = True
    deskew_angle = _estimate_deskew_angle(image)
    if abs(deskew_angle) >= 1:
        image = image.rotate(
            deskew_angle,
            resample=Image.Resampling.BICUBIC,
            expand=False,
            fillcolor=255,
        )
    image = ImageEnhance.Contrast(image).enhance(1.25)
    image = image.filter(ImageFilter.UnsharpMask(radius=1.2, percent=140, threshold=3))
    output = io.BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue(), {
        "original_size": original_size,
        "processed_size": list(image.size),
        "grayscale": True,
        "upscaled": upscaled,
        "deskew_angle": deskew_angle,
    }


def _tesseract_command() -> str | None:
    configured = os.environ.get("STUDYFORGE_TESSERACT_CMD", "").strip()
    if configured:
        return configured
    discovered = shutil.which("tesseract")
    if discovered:
        return discovered
    candidates = [
        str(Path(os.environ.get("ProgramFiles", "")) / "Tesseract-OCR" / "tesseract.exe"),
        str(
            Path(os.environ.get("ProgramFiles(x86)", ""))
            / "Tesseract-OCR"
            / "tesseract.exe"
        ),
        str(
            Path(os.environ.get("LOCALAPPDATA", ""))
            / "Programs"
            / "Tesseract-OCR"
            / "tesseract.exe"
        ),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def _powershell_command() -> str | None:
    return shutil.which("powershell.exe") or shutil.which("powershell")


def _windows_ocr_info() -> dict[str, Any]:
    if os.name != "nt" or not WINDOWS_OCR_SCRIPT.is_file():
        return {
            "available": False,
            "reason": "windows_media_ocr_unavailable",
            "languages": [],
        }
    with WINDOWS_OCR_LOCK:
        if WINDOWS_OCR_CACHE:
            return dict(WINDOWS_OCR_CACHE)
        powershell = _powershell_command()
        if not powershell:
            WINDOWS_OCR_CACHE.update(
                {
                    "available": False,
                    "reason": "powershell_not_found",
                    "languages": [],
                }
            )
            return dict(WINDOWS_OCR_CACHE)
        try:
            result = subprocess.run(
                [
                    powershell,
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(WINDOWS_OCR_SCRIPT),
                    "-ListLanguages",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
                check=False,
            )
            payload = json.loads(result.stdout.lstrip("\ufeff").strip())
            WINDOWS_OCR_CACHE.update(
                {
                    **payload,
                    "available": bool(
                        result.returncode == 0
                        and payload.get("available")
                        and payload.get("languages")
                    ),
                    "reason": (
                        ""
                        if result.returncode == 0
                        else (result.stderr or "windows_ocr_probe_failed")
                    ),
                }
            )
        except (
            OSError,
            subprocess.TimeoutExpired,
            json.JSONDecodeError,
        ) as exc:
            WINDOWS_OCR_CACHE.update(
                {
                    "available": False,
                    "reason": f"windows_ocr_probe_failed: {exc}",
                    "languages": [],
                }
            )
        return dict(WINDOWS_OCR_CACHE)


def _ocr_timeout_seconds(default: float = 90.0) -> float:
    try:
        value = float(
            os.environ.get(
                "STUDYFORGE_OCR_TIMEOUT_SECONDS",
                str(default),
            )
        )
    except (TypeError, ValueError):
        value = default
    return max(5.0, min(600.0, value))


def _ocr_with_windows(image_bytes: bytes) -> dict[str, Any] | None:
    info = _windows_ocr_info()
    if not info.get("available"):
        return None
    powershell = _powershell_command()
    if not powershell:
        return None
    languages = info.get("languages") or []
    requested_language = os.environ.get(
        "STUDYFORGE_WINDOWS_OCR_LANGUAGE",
        "",
    ).strip()
    language_tags = [
        str(item.get("language_tag", ""))
        for item in languages
        if item.get("language_tag")
    ]
    language = (
        requested_language
        if requested_language in language_tags
        else next(
            (tag for tag in language_tags if tag.lower().startswith("zh")),
            language_tags[0] if language_tags else "",
        )
    )
    def run_ocr(
        image_content: bytes,
        preprocessing: dict[str, Any],
    ) -> dict[str, Any] | None:
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                prefix="studyforge-ocr-",
                suffix=".png",
                delete=False,
            ) as handle:
                handle.write(image_content)
                temporary_path = Path(handle.name)
            command = [
                powershell,
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(WINDOWS_OCR_SCRIPT),
                "-InputPath",
                str(temporary_path),
            ]
            if language:
                command.extend(["-LanguageTag", language])
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=_ocr_timeout_seconds(),
                check=False,
            )
            if result.returncode != 0:
                return None
            payload = json.loads(result.stdout.lstrip("\ufeff").strip())
        except (
            OSError,
            subprocess.TimeoutExpired,
            json.JSONDecodeError,
        ):
            return None
        finally:
            if temporary_path is not None:
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError:
                    pass
        words: list[dict[str, Any]] = []
        for line_index, line in enumerate(payload.get("lines") or []):
            line_words = line.get("words") or []
            line_top = min(
                (
                    float(word.get("top", 0))
                    for word in line_words
                ),
                default=0,
            )
            for word in line_words:
                text = str(word.get("text", "")).strip()
                if not text:
                    continue
                words.append(
                    {
                        "text": text,
                        "confidence": None,
                        "confidence_available": False,
                        "left": round(float(word.get("left", 0)), 2),
                        "top": round(float(word.get("top", 0)), 2),
                        "width": round(float(word.get("width", 0)), 2),
                        "height": round(float(word.get("height", 0)), 2),
                        "line_index": line_index,
                        "line_text": str(line.get("text", "")).strip(),
                        "line_top": round(line_top, 2),
                    }
                )
        if not words:
            return None
        return {
            "engine": "windows-media-ocr",
            "language": payload.get("language") or language,
            "text": str(payload.get("text", "")).strip()
            or " ".join(item["text"] for item in words),
            "confidence": payload.get("confidence"),
            "confidence_available": bool(
                payload.get("confidence_available", False)
            ),
            "confidence_source": "engine_does_not_expose_word_confidence",
            "words": words,
            "image_width": int(
                payload.get("image_width")
                or preprocessing["processed_size"][0]
            ),
            "image_height": int(
                payload.get("image_height")
                or preprocessing["processed_size"][1]
            ),
            "preprocessing": preprocessing,
        }

    from PIL import Image

    with Image.open(io.BytesIO(image_bytes)) as original:
        original_size = list(original.size)
    raw = run_ocr(
        image_bytes,
        {
            "original_size": original_size,
            "processed_size": original_size,
            "preprocessing": "none",
            "upscaled": False,
            "deskew_angle": 0,
        },
    )
    if raw is not None and len(raw["text"]) >= 20:
        return raw
    prepared, preprocessing = _prepare_ocr_image(image_bytes)
    enhanced = run_ocr(prepared, preprocessing)
    candidates = [item for item in (raw, enhanced) if item is not None]
    return max(candidates, key=lambda item: len(item["text"])) if candidates else None


def recognize_image_text(image_bytes: bytes) -> dict[str, Any] | None:
    """Run the configured local OCR engine on an image asset."""

    return _ocr_page_image(image_bytes)


def _paddle_model_roots() -> list[Path]:
    roots = [
        Path(os.environ.get("PADDLEOCR_HOME", "")).expanduser()
        if os.environ.get("PADDLEOCR_HOME")
        else None,
        Path.home() / ".paddleocr",
        Path.home() / ".paddlex",
    ]
    return [path.resolve() for path in roots if path is not None]


def ocr_health() -> dict[str, Any]:
    """Inspect installed OCR engines without running a model or downloading files."""
    engines: list[dict[str, Any]] = []
    paddle_installed = importlib.util.find_spec("paddleocr") is not None
    paddle_runtime = importlib.util.find_spec("paddle") is not None
    paddle_numpy = importlib.util.find_spec("numpy") is not None
    model_roots = _paddle_model_roots()
    model_dirs: list[str] = []
    for path in model_roots:
        try:
            if path.is_dir() and any(path.iterdir()):
                model_dirs.append(str(path))
        except OSError:
            continue
    paddle_reason = ""
    if not paddle_installed:
        paddle_reason = "paddleocr package is not installed"
    elif not paddle_runtime:
        paddle_reason = "paddlepaddle runtime is not installed"
    elif not paddle_numpy:
        paddle_reason = "numpy is not installed"
    engines.append(
        {
            "name": "paddleocr",
            "version": _package_version("paddleocr"),
            "installed": paddle_installed,
            "runtime_installed": paddle_runtime and paddle_numpy,
            "runtime_version": _package_version("paddlepaddle"),
            "model_assets_found": bool(model_dirs),
            "model_directories": model_dirs,
            "runtime_ready": bool(
                paddle_installed and paddle_runtime and paddle_numpy
            ),
            "preferred_language": "ch",
            "supports_mixed_cjk_english": True,
            "reason": paddle_reason,
        }
    )

    tesseract = _tesseract_command()
    tesseract_version = ""
    languages: list[str] = []
    tesseract_reason = ""
    if tesseract:
        try:
            version_result = subprocess.run(
                [tesseract, "--version"],
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
            tesseract_version = (
                version_result.stdout or version_result.stderr
            ).splitlines()[0].strip()
            lang_result = subprocess.run(
                [tesseract, "--list-langs"],
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
            languages = [
                line.strip()
                for line in lang_result.stdout.splitlines()
                if line.strip()
                and not line.casefold().startswith("list of available")
            ]
            if lang_result.returncode != 0:
                tesseract_reason = (
                    lang_result.stderr.strip()
                    or "tesseract language listing failed"
                )
        except (OSError, subprocess.TimeoutExpired) as exc:
            tesseract_reason = f"tesseract probe failed: {exc}"
    else:
        tesseract_reason = "tesseract executable was not found"
    mixed_languages = "eng" in languages and (
        "chi_sim" in languages or "chi_tra" in languages
    )
    engines.append(
        {
            "name": "tesseract",
            "installed": bool(tesseract),
            "executable": tesseract or "",
            "version": tesseract_version,
            "languages": languages,
            "runtime_ready": bool(
                tesseract and "eng" in languages and tesseract_version
            ),
            "supports_mixed_cjk_english": mixed_languages,
            "language_argument": "eng+chi_sim",
            "reason": tesseract_reason,
        }
    )
    windows_ocr = _windows_ocr_info()
    engines.append(
        {
            "name": "windows_media_ocr",
            "installed": bool(windows_ocr.get("available")),
            "version": "Windows.Media.Ocr",
            "languages": [
                item.get("language_tag", "")
                for item in windows_ocr.get("languages", [])
                if item.get("language_tag")
            ],
            "language_details": windows_ocr.get("languages", []),
            "runtime_ready": bool(windows_ocr.get("available")),
            "supports_mixed_cjk_english": bool(
                any(
                    str(item).lower().startswith("zh")
                    for item in (
                        language.get("language_tag", "")
                        for language in windows_ocr.get("languages", [])
                    )
                )
            ),
            "confidence_available": False,
            "reason": windows_ocr.get("reason", ""),
            "limitation": (
                "Windows OCR returns coordinates but no per-word confidence; "
                "results are conservatively marked for review."
            ),
        }
    )

    paddle_ready = engines[0]["runtime_ready"]
    tesseract_ready = engines[1]["runtime_ready"]
    windows_ready = engines[2]["runtime_ready"]
    if paddle_ready:
        status = "available"
        preferred = "paddleocr"
    elif tesseract_ready:
        status = "available_with_limitations" if not mixed_languages else "available"
        preferred = "tesseract"
    elif windows_ready:
        status = "available_with_limitations"
        preferred = "windows_media_ocr"
    else:
        status = "OCR_UNAVAILABLE"
        preferred = ""
    return {
        "status": status,
        "preferred_engine": preferred,
        "engines": engines,
        "platform": platform.platform(),
        "python_version": sys.version.split()[0],
        "cpu_count": os.cpu_count(),
        "gpu_command_available": bool(shutil.which("nvidia-smi")),
        "mixed_language_ready": bool(
            (paddle_ready)
            or (tesseract_ready and mixed_languages)
            or (
                windows_ready
                and engines[2]["supports_mixed_cjk_english"]
            )
        ),
        "real_engine_run_verified": False,
        "verification_note": (
            "Health only checks installation and model availability. "
            "Run the OCR acceptance suite to verify recognition quality."
        ),
    }


def _package_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return ""


def _ocr_with_paddle(image_bytes: bytes) -> dict[str, Any] | None:
    try:
        import numpy as np
        from paddleocr import PaddleOCR
        from PIL import Image
    except (ImportError, OSError):
        return None
    processed_bytes, preprocessing = _prepare_ocr_image(image_bytes)
    try:
        with Image.open(io.BytesIO(processed_bytes)) as image:
            array = np.array(image.convert("RGB"))
        engine = getattr(PADDLE_ENGINE_LOCAL, "engine", None)
        if engine is None:
            try:
                engine = PaddleOCR(
                    use_angle_cls=True,
                    lang="ch",
                    show_log=False,
                )
            except TypeError:
                engine = PaddleOCR(lang="ch")
            PADDLE_ENGINE_LOCAL.engine = engine
        if hasattr(engine, "ocr"):
            raw_result = engine.ocr(array, cls=True)
        else:
            raw_result = list(engine.predict(array))
    except Exception:
        return None
    words: list[dict[str, Any]] = []
    confidences: list[float] = []
    if isinstance(raw_result, dict):
        candidates = raw_result
    elif raw_result and isinstance(raw_result, list):
        candidates = raw_result[0]
    else:
        candidates = []
    if isinstance(candidates, dict):
        texts = candidates.get("rec_texts") or []
        scores = candidates.get("rec_scores") or []
        polygons = candidates.get("rec_polys") or candidates.get("dt_polys") or []
        candidates = [
            [
                polygon.tolist() if hasattr(polygon, "tolist") else polygon,
                (text, score),
            ]
            for polygon, text, score in zip(polygons, texts, scores)
        ]
    for item in candidates or []:
        try:
            box, payload = item
            text, confidence = payload
        except (TypeError, ValueError):
            continue
        if not str(text).strip():
            continue
        xs = [float(point[0]) for point in box]
        ys = [float(point[1]) for point in box]
        words.append(
            {
                "text": str(text).strip(),
                "confidence": round(float(confidence), 4),
                "left": round(min(xs), 2),
                "top": round(min(ys), 2),
                "width": round(max(xs) - min(xs), 2),
                "height": round(max(ys) - min(ys), 2),
            }
        )
        confidences.append(float(confidence) * 100)
    if not words:
        return None
    return {
        "engine": "paddleocr",
        "language": "ch",
        "text": " ".join(item["text"] for item in words),
        "confidence": round(sum(confidences) / len(confidences) / 100, 4),
        "words": words,
        "image_width": preprocessing["processed_size"][0],
        "image_height": preprocessing["processed_size"][1],
        "preprocessing": preprocessing,
    }


def _ocr_with_tesseract(
    image_bytes: bytes,
    *,
    language: str = "eng+chi_sim",
) -> dict[str, Any] | None:
    command = _tesseract_command()
    if not command:
        return None
    processed_bytes, preprocessing = _prepare_ocr_image(image_bytes)
    for language_option in (language, "eng"):
        try:
            result = subprocess.run(
                [
                    command,
                    "stdin",
                    "stdout",
                    "-l",
                    language_option,
                    "--psm",
                    "6",
                    "tsv",
                ],
                input=processed_bytes,
                capture_output=True,
                check=False,
                timeout=_ocr_timeout_seconds(),
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode != 0 or not result.stdout:
            continue
        lines = result.stdout.decode("utf-8", errors="replace").splitlines()
        if not lines:
            continue
        header = lines[0].split("\t")
        indexes = {name: index for index, name in enumerate(header)}
        words: list[dict[str, Any]] = []
        confidences: list[float] = []
        for row in lines[1:]:
            values = row.split("\t")
            if len(values) < len(header):
                continue
            text = values[indexes.get("text", len(values) - 1)].strip()
            try:
                confidence = float(values[indexes.get("conf", 10)])
            except ValueError:
                confidence = -1
            if not text or confidence < 0:
                continue
            words.append(
                {
                    "text": text,
                    "confidence": round(confidence / 100, 4),
                    "left": int(values[indexes.get("left", 6)] or 0),
                    "top": int(values[indexes.get("top", 7)] or 0),
                    "width": int(values[indexes.get("width", 8)] or 0),
                    "height": int(values[indexes.get("height", 9)] or 0),
                }
            )
            confidences.append(confidence)
        if words:
            try:
                from PIL import Image

                with Image.open(io.BytesIO(image_bytes)) as image:
                    image_width, image_height = image.size
            except Exception:
                image_width, image_height = 0, 0
            return {
                "engine": "tesseract",
                "language": language_option,
                "text": " ".join(item["text"] for item in words),
                "confidence": round(sum(confidences) / len(confidences) / 100, 4),
                "words": words,
                "image_width": image_width,
                "image_height": image_height,
                "preprocessing": preprocessing,
            }
    return None


def _ocr_page_image(image_bytes: bytes) -> dict[str, Any] | None:
    requested = os.environ.get(
        "STUDYFORGE_PREFERRED_OCR_ENGINE",
        "",
    ).strip().casefold()
    engines = {
        "paddleocr": _ocr_with_paddle,
        "tesseract": _ocr_with_tesseract,
        "windows_media_ocr": _ocr_with_windows,
        "windows-media-ocr": _ocr_with_windows,
    }
    order = list(engines)
    if requested in engines:
        order.remove(requested)
        order.insert(0, requested)
    for engine_name in order:
        result = engines[engine_name](image_bytes)
        if result is None:
            continue
        result["requested_engine"] = requested or result.get("engine")
        result["engine_fallback"] = bool(
            requested
            and result.get("engine")
            not in {requested, "windows-media-ocr"}
            and not (
                requested == "windows_media_ocr"
                and result.get("engine") == "windows-media-ocr"
            )
        )
        return result
    return None


def _ocr_quality_report(
    result: dict[str, Any],
    *,
    page_width: float,
    page_height: float,
) -> dict[str, Any]:
    words = result.get("words") or []
    image_width = max(1.0, float(result.get("image_width") or 1))
    image_height = max(1.0, float(result.get("image_height") or 1))
    page_area = max(1.0, page_width * page_height)
    covered_area = 0.0
    for word in words:
        covered_area += max(
            0.0,
            float(word.get("width", 0)) / image_width * page_width,
        ) * max(
            0.0,
            float(word.get("height", 0)) / image_height * page_height,
        )
    coverage = min(1.0, covered_area / page_area)
    text_chars = len(str(result.get("text", "")).replace(" ", ""))
    raw_confidence = result.get("confidence")
    confidence = (
        float(raw_confidence)
        if raw_confidence is not None
        else None
    )
    issues: list[str] = []
    if confidence is None:
        issues.append("ocr_confidence_unavailable")
    elif confidence < OCR_LOW_CONFIDENCE / 100:
        issues.append("ocr_low_confidence")
    if len(words) < 5 and text_chars < 40 and coverage < 0.01:
        issues.append("ocr_result_sparse")
    return {
        "engine": result.get("engine"),
        "confidence": (
            round(confidence, 4)
            if confidence is not None
            else None
        ),
        "confidence_available": confidence is not None,
        "word_count": len(words),
        "text_chars": text_chars,
        "coverage_ratio": round(coverage, 4),
        "complete": not issues,
        "issues": issues,
    }


def _ocr_result_blocks(
    *,
    page_number: int,
    result: dict[str, Any],
    page_width: float,
    page_height: float,
    start_index: int,
    needs_review: bool,
) -> list[dict[str, Any]]:
    words = sorted(
        result.get("words") or [],
        key=lambda item: (float(item.get("top", 0)), float(item.get("left", 0))),
    )
    if not words:
        return []
    image_width = max(1.0, float(result.get("image_width") or 1))
    image_height = max(1.0, float(result.get("image_height") or 1))
    rows: list[list[dict[str, Any]]] = []
    if any(word.get("line_index") is not None for word in words):
        grouped_lines: dict[int, list[dict[str, Any]]] = {}
        for word in words:
            grouped_lines.setdefault(
                int(word.get("line_index") or 0),
                [],
            ).append(word)
        for line_index in sorted(grouped_lines):
            grouped_lines[line_index].sort(
                key=lambda item: float(item.get("left", 0))
            )
            rows.append(grouped_lines[line_index])
    else:
        for word in words:
            top = float(word.get("top", 0))
            tolerance = max(
                5.0,
                float(word.get("height", 10)) * 0.5,
            )
            if (
                rows
                and abs(float(rows[-1][0].get("top", 0)) - top)
                <= tolerance
            ):
                rows[-1].append(word)
            else:
                rows.append([word])
    lines: list[_Line] = []
    for row in rows:
        row.sort(key=lambda item: float(item.get("left", 0)))
        text = " ".join(
            str(item.get("text", "")).strip() for item in row
        ).strip()
        if not text or not any(
            char.isalnum() or "\u4e00" <= char <= "\u9fff"
            for char in text
        ):
            continue
        left = min(float(item.get("left", 0)) for item in row)
        right = max(
            float(item.get("left", 0)) + float(item.get("width", 0))
            for item in row
        )
        top = min(float(item.get("top", 0)) for item in row)
        bottom = max(
            float(item.get("top", 0)) + float(item.get("height", 0))
            for item in row
        )
        bbox = [
            left / image_width * page_width,
            page_height - bottom / image_height * page_height,
            right / image_width * page_width,
            page_height - top / image_height * page_height,
        ]
        lines.append(
            _Line(
                text,
                bbox,
                max(8.0, (bbox[3] - bbox[1]) * 0.8),
                [
                    (
                        str(item.get("text", "")).strip(),
                        [
                            float(item.get("left", 0))
                            / image_width
                            * page_width,
                            page_height
                            - (
                                float(item.get("top", 0))
                                + float(item.get("height", 0))
                            )
                            / image_height
                            * page_height,
                            (
                                float(item.get("left", 0))
                                + float(item.get("width", 0))
                            )
                            / image_width
                            * page_width,
                            page_height
                            - float(item.get("top", 0))
                            / image_height
                            * page_height,
                        ],
                    )
                    for item in row
                ],
                False,
            )
        )
    confidences = [
        float(item.get("confidence", 0))
        for item in words
        if item.get("confidence") is not None
    ]
    line_confidence = (
        sum(confidences) / len(confidences)
        if confidences
        else None
    )
    blocks: list[dict[str, Any]] = []
    for line_index, line in enumerate(_merge_adjacent_text(lines)):
        bbox = line.bbox
        block_type = _classify_text_block(
            line.text,
            bbox,
            page_number=page_number,
            page_width=page_width,
            page_height=page_height,
            font_size=line.font_size,
            max_font_size=16.0,
        )
        if (
            block_type in {"heading", "title"}
            and len(line.text) > 55
        ):
            block_type = "paragraph"
        if block_type != "page_number" and bbox[3] <= page_height * 0.055:
            block_type = "footer"
        elif block_type != "page_number" and bbox[1] >= page_height * 0.965:
            block_type = "header"
        block = _block(
            page_number,
            start_index + line_index,
            block_type,
            bbox,
            text=line.text,
            source="ocr",
            confidence=(
                line_confidence
                if line_confidence is not None
                else 0.0
            ),
            needs_review=(
                needs_review
                or line_confidence is None
                or line_confidence < OCR_LOW_CONFIDENCE / 100
            ),
            ocr_confidence=line_confidence,
            ocr_confidence_available=line_confidence is not None,
            ocr_words=[
                item
                for item in words
                if bbox[0]
                - 2
                <= item.get("left", 0) / image_width * page_width
                <= bbox[2] + 2
                and bbox[1]
                - 2
                <= page_height
                - (
                    item.get("top", 0) + item.get("height", 0)
                )
                / image_height
                * page_height
                <= bbox[3] + 2
            ],
            ocr_image_size=[image_width, image_height],
        )
        if line_confidence is None:
            block["confidence"] = None
        blocks.append(block)
    return blocks


def _mark_scan_background_images(
    elements: list[dict[str, Any]],
    *,
    page_width: float,
    page_height: float,
) -> None:
    page_area = max(1.0, page_width * page_height)
    for block in elements:
        if block.get("type") != "image":
            continue
        bbox = block.get("bbox") or [0, 0, 0, 0]
        coverage = (
            max(0.0, float(bbox[2]) - float(bbox[0]))
            * max(0.0, float(bbox[3]) - float(bbox[1]))
            / page_area
        )
        if coverage >= 0.75:
            block["is_scan_background"] = True
            block["is_decorative"] = True
            block["image_role"] = "scanned_page_background"


def _extract_pdf_pypdf(
    content: bytes,
    *,
    force_ocr_pages: set[int] | None = None,
) -> tuple[str, int, str, dict[str, Any], list[DocumentAsset]]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise LiteratureInputError("当前环境缺少 PDF 解析组件") from exc
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise LiteratureInputError("暂不支持加密 PDF，请先解除密码保护")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise LiteratureInputError(f"PDF 最多支持 {MAX_PDF_PAGES} 页")
        pages: list[dict[str, Any]] = []
        assets: list[DocumentAsset] = []
        asset_ids_by_hash: dict[str, str] = {}
        page_texts: list[str] = []
        low_confidence_pages: list[int] = []
        ocr_available = False
        ocr_engines: set[str] = set()
        for page_index, page in enumerate(reader.pages, start=1):
            lines, page_width, page_height, page_geometry = _pdf_lines_pypdf(page)
            max_font = max((line.font_size for line in lines), default=11.0)
            tables, lines, next_index = _table_from_lines(
                lines,
                page_index,
                1,
                page_width,
            )
            lines = _explode_wide_line_parts(lines, page_width)
            elements: list[dict[str, Any]] = list(tables)
            placements = _pdf_image_placements(reader, page)
            page_images = list(page.images)
            max_image_coverage = 0.0
            for image_index, image in enumerate(page_images, start=1):
                resource_name = image.name.rsplit(".", 1)[0].lstrip("/")
                resolved_boxes = placements.get(resource_name) or []
                position_resolved = bool(resolved_boxes)
                if resolved_boxes:
                    placement_boxes = [
                        _canonical_pdf_box(
                            box,
                            source_width=float(page_geometry["source_width"]),
                            source_height=float(page_geometry["source_height"]),
                            crop_left=float(page_geometry["crop_left"]),
                            crop_bottom=float(page_geometry["crop_bottom"]),
                            rotation=int(page_geometry["rotation"]),
                        )
                        for box in resolved_boxes
                    ]
                else:
                    try:
                        intrinsic_width, intrinsic_height = image.image.size
                        aspect = intrinsic_width / max(1, intrinsic_height)
                    except Exception:
                        aspect = 1.5
                    box_width = page_width * 0.55
                    box_height = min(page_height * 0.38, box_width / max(0.2, aspect))
                    placement_boxes = [
                        [
                            (page_width - box_width) / 2,
                            (page_height - box_height) / 2,
                            (page_width + box_width) / 2,
                            (page_height + box_height) / 2,
                        ]
                    ]
                mime_type = mimetypes.guess_type(image.name)[0] or "image/png"
                for placement_index, bbox in enumerate(
                    placement_boxes,
                    start=1,
                ):
                    max_image_coverage = max(
                        max_image_coverage,
                        max(0.0, (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]))
                        / max(1.0, page_width * page_height),
                    )
                    asset_id, _created = _append_deduped_image_asset(
                        assets,
                        asset_ids_by_hash,
                        content=image.data,
                        filename_hint=image.name,
                        mime_type=mime_type,
                        kind="image",
                        page_number=page_index,
                        bbox=bbox,
                    )
                    occurrence_id = (
                        f"p{page_index}_occ_image_{image_index}_"
                        f"{placement_index}"
                    )
                    elements.append(
                        _block(
                            page_index,
                            next_index,
                            "image",
                            bbox,
                            asset_id=asset_id,
                            image_occurrence_id=occurrence_id,
                            placement=(
                                "embedded"
                                if position_resolved
                                else "position_unresolved"
                            ),
                            position_status=(
                                "pdf_content_stream"
                                if position_resolved
                                else "unavailable"
                            ),
                            bbox_estimated=not position_resolved,
                            needs_review=not position_resolved,
                        )
                    )
                    next_index += 1

            for line in _merge_adjacent_text(lines):
                block_type = _classify_text_block(
                    line.text,
                    line.bbox,
                    page_number=page_index,
                    page_width=page_width,
                    page_height=page_height,
                    font_size=line.font_size,
                    max_font_size=max_font,
                    bbox_estimated=line.bbox_estimated,
                )
                if (
                    block_type != "page_number"
                    and line.bbox[3] <= page_height * 0.055
                ):
                    block_type = "footer"
                elif (
                    block_type != "page_number"
                    and line.bbox[1] >= page_height * 0.965
                ):
                    block_type = "header"
                elements.append(
                    _block(
                        page_index,
                        next_index,
                        block_type,
                        line.bbox,
                        text=line.text,
                        font_size=round(line.font_size, 2),
                        bbox_estimated=line.bbox_estimated,
                    )
                )
                next_index += 1

            plain_text = " ".join(line.text for line in lines).strip()
            text_health = _text_layer_health(
                plain_text,
                page_width=page_width,
                page_height=page_height,
                block_count=len(lines),
                image_count=len(page_images),
            )
            ocr_result = None
            ocr_quality = None
            ocr_source_asset_id = None
            scan_candidate = bool(
                page_images
                and max_image_coverage >= 0.42
                and text_health["needs_ocr"]
            )
            if scan_candidate:
                _mark_scan_background_images(
                    elements,
                    page_width=page_width,
                    page_height=page_height,
                )
            if (
                (
                    scan_candidate
                    or (
                        force_ocr_pages is not None
                        and page_index in force_ocr_pages
                    )
                )
                and page_images
                and (force_ocr_pages is None or page_index in force_ocr_pages)
            ):
                largest = max(page_images, key=lambda item: len(item.data))
                ocr_source_asset_id = (
                    f"p{page_index}-image-{page_images.index(largest) + 1}"
                )
                ocr_result = _ocr_page_image(largest.data)
                if ocr_result is None:
                    elements.append(
                        _block(
                            page_index,
                            next_index,
                            "text",
                            [0, 0, page_width, page_height],
                            text=f"⟦SCANNED_PAGE:{page_index}: OCR engine unavailable⟧",
                            ocr_status="unavailable",
                            source="ocr_unavailable",
                            needs_review=True,
                            confidence=0.0,
                        )
                    )
                    next_index += 1
                else:
                    ocr_available = True
                    ocr_engines.add(str(ocr_result["engine"]))
                    ocr_quality = _ocr_quality_report(
                        ocr_result,
                        page_width=page_width,
                        page_height=page_height,
                    )
                    if not ocr_quality["complete"]:
                        low_confidence_pages.append(page_index)
                    ocr_blocks = _ocr_result_blocks(
                        page_number=page_index,
                        result=ocr_result,
                        page_width=page_width,
                        page_height=page_height,
                        start_index=next_index,
                        needs_review=not ocr_quality["complete"],
                    )
                    elements.extend(ocr_blocks)
                    next_index += len(ocr_blocks)

            elements = [
                _clip_block_to_page(
                    block,
                    page_width=page_width,
                    page_height=page_height,
                )
                for block in elements
            ]
            elements = [
                _decorate_block(block, page_width=page_width)
                for block in elements
            ]
            _associate_captions(elements, page_width)
            ordered, layout_name, layout_info = _order_page_elements(
                elements,
                page_width,
            )
            for order, block in enumerate(ordered):
                block["reading_order"] = order
            page_text = _page_text(ordered)
            page = {
                "page_number": page_index,
                "page_width": round(page_width, 2),
                "page_height": round(page_height, 2),
                "width": round(page_width, 2),
                "height": round(page_height, 2),
                "bbox_origin": "bottom_left",
                "coordinate_schema_version": 2,
                "rotation": page_geometry["rotation"],
                "crop_box": page_geometry["crop_box"],
                "media_box": page_geometry["media_box"],
                "source_bbox_origin": "bottom_left",
                "layout": layout_name,
                "layout_info": layout_info,
                "blocks": ordered,
                "text": page_text,
                "text_layer": text_health,
                    "scan_candidate": scan_candidate,
                    "max_image_coverage": round(max_image_coverage, 4),
                "ocr": {
                    "status": (
                        "recognized"
                        if ocr_result and page_index not in low_confidence_pages
                        else "low_confidence"
                        if page_index in low_confidence_pages
                        else "not_required"
                        if not scan_candidate
                        else "unavailable"
                    ),
                    "executed": ocr_result is not None,
                    "confidence": (
                        ocr_result["confidence"] if ocr_result else None
                    ),
                    "source_asset_id": (
                        ocr_source_asset_id if ocr_result else None
                    ),
                    "preprocessing": (
                        ocr_result.get("preprocessing")
                        if ocr_result
                        else None
                    ),
                    "quality": (
                        ocr_quality if ocr_result else None
                    ),
                },
            }
            page["quality"] = _page_quality_report(page)
            pages.append(page)
            page_texts.append(page_text)
        title = ""
        if reader.metadata:
            title = str(reader.metadata.title or "").strip()
        _mark_repeated_marginalia(pages)
        _mark_repeated_decorative_images(pages)
        _enrich_figure_relationships(pages)
        image_filter = classify_document_images(pages)
        for page in pages:
            page["quality"] = _page_quality_report(page)
        layout = {
            "schema_version": 1,
            "coordinate_schema_version": 2,
            "bbox_origin": "bottom_left",
            "parser": "pypdf-coordinate-fallback",
            "file_type": "pdf",
            "page_count": len(reader.pages),
            "pages": pages,
            "image_filter": image_filter,
            "quality": _document_quality_report(pages),
            "ocr": {
                "engine": (
                    ",".join(sorted(ocr_engines)) if ocr_engines else None
                ),
                "available": ocr_available,
                "low_confidence_pages": low_confidence_pages,
                "requires_reprocess": bool(low_confidence_pages),
            },
            "warnings": (
                ["本机未安装 Tesseract，扫描页仅保留原图与待 OCR 标记"]
                if not ocr_available
                and any(
                    page["ocr"]["status"] == "unavailable" for page in pages
                )
                else []
            ),
        }
        return (
            "\n\n".join(page_texts),
            len(reader.pages),
            title,
            layout,
            assets,
        )
    except LiteratureInputError:
        raise
    except Exception as exc:
        raise LiteratureInputError("PDF 文件损坏或无法读取") from exc


def _load_pymupdf() -> Any | None:
    try:
        import pymupdf

        return pymupdf
    except (ImportError, OSError):
        try:
            import fitz

            return fitz
        except (ImportError, OSError):
            return None


def _pdfplumber_lines(page: Any) -> list[_Line]:
    words = page.extract_words(
        keep_blank_chars=False,
        use_text_flow=False,
        extra_attrs=["fontname", "size"],
    )
    rows: list[list[dict[str, Any]]] = []
    for word in sorted(words, key=lambda item: (float(item["top"]), float(item["x0"]))):
        top = float(word["top"])
        if rows and abs(float(rows[-1][0]["top"]) - top) <= 3:
            rows[-1].append(word)
        else:
            rows.append([word])
    lines: list[_Line] = []
    for row in rows:
        row.sort(key=lambda item: float(item["x0"]))
        text = " ".join(str(item.get("text", "")) for item in row).strip()
        if not text:
            continue
        bbox = [
            float(min(item["x0"] for item in row)),
            float(page.height - max(item["bottom"] for item in row)),
            float(max(item["x1"] for item in row)),
            float(page.height - min(item["top"] for item in row)),
        ]
        parts = [
            (
                str(item.get("text", "")),
                [
                    float(item["x0"]),
                    float(page.height - float(item["bottom"])),
                    float(item["x1"]),
                    float(page.height - float(item["top"])),
                ],
            )
            for item in row
        ]
        font_sizes = [
            float(item.get("size", 11))
            for item in row
            if item.get("size") is not None
        ]
        lines.append(
            _Line(
                text,
                bbox,
                max(font_sizes, default=11.0),
                parts,
            )
        )
    return lines


def _extract_pdf_pdfplumber(
    content: bytes,
    *,
    force_ocr_pages: set[int] | None = None,
) -> tuple[str, int, str, dict[str, Any], list[DocumentAsset]]:
    try:
        import pdfplumber
        from PIL import Image
    except (ImportError, OSError) as exc:
        raise LiteratureInputError("当前环境缺少 pdfplumber 解析组件") from exc
    pages: list[dict[str, Any]] = []
    assets: list[DocumentAsset] = []
    asset_ids_by_hash: dict[str, str] = {}
    page_texts: list[str] = []
    low_confidence_pages: list[int] = []
    ocr_engines: set[str] = set()
    try:
        with pdfplumber.open(io.BytesIO(content)) as document:
            if len(document.pages) > MAX_PDF_PAGES:
                raise LiteratureInputError(f"PDF 最多支持 {MAX_PDF_PAGES} 页")
            for page_index, page in enumerate(document.pages, start=1):
                page_width = float(page.width)
                page_height = float(page.height)
                lines = _pdfplumber_lines(page)
                max_font = max((line.font_size for line in lines), default=11.0)
                elements: list[dict[str, Any]] = []
                next_index = 1
                table_boxes: list[list[float]] = []
                try:
                    for table in page.find_tables():
                        rows = table.extract() or []
                        bbox = [
                            float(table.bbox[0]),
                            float(page_height - table.bbox[3]),
                            float(table.bbox[2]),
                            float(page_height - table.bbox[1]),
                        ]
                        table_boxes.append(bbox)
                        elements.append(
                            _block(
                                page_index,
                                next_index,
                                "table",
                                bbox,
                                rows=rows,
                                text="\n".join(
                                    " | ".join(str(cell or "") for cell in row)
                                    for row in rows
                                ),
                                source="pdfplumber_table",
                            )
                        )
                        next_index += 1
                except Exception:
                    pass
                image_count = 0
                max_image_coverage = 0.0
                for image in page.images or []:
                    stream = image.get("stream")
                    if stream is None or not hasattr(stream, "get_data"):
                        continue
                    image_count += 1
                    bbox = [
                        float(image["x0"]),
                        float(page_height - image["bottom"]),
                        float(image["x1"]),
                        float(page_height - image["top"]),
                    ]
                    max_image_coverage = max(
                        max_image_coverage,
                        max(0.0, (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]))
                        / max(1.0, page_width * page_height),
                    )
                    asset_id, _created = _append_deduped_image_asset(
                        assets,
                        asset_ids_by_hash,
                        content=bytes(stream.get_data()),
                        filename_hint=f"image-{image_count}.png",
                        mime_type="image/png",
                        kind="image",
                        page_number=page_index,
                        bbox=bbox,
                    )
                    elements.append(
                        _block(
                            page_index,
                            next_index,
                            "image",
                            bbox,
                            asset_id=asset_id,
                            image_occurrence_id=(
                                f"p{page_index}_occ_image_{image_count}"
                            ),
                            placement="embedded",
                        )
                    )
                    next_index += 1
                for line in _merge_adjacent_text(lines):
                    center = _bbox_center(line.bbox)
                    if any(
                        box[0] <= center[0] <= box[2]
                        and box[1] <= center[1] <= box[3]
                        for box in table_boxes
                    ):
                        continue
                    block_type = _classify_text_block(
                        line.text,
                        line.bbox,
                        page_number=page_index,
                        page_width=page_width,
                        page_height=page_height,
                        font_size=line.font_size,
                        max_font_size=max_font,
                    )
                    if (
                        block_type != "page_number"
                        and line.bbox[3] <= page_height * 0.055
                    ):
                        block_type = "footer"
                    elif (
                        block_type != "page_number"
                        and line.bbox[1] >= page_height * 0.965
                    ):
                        block_type = "header"
                    elements.append(
                        _block(
                            page_index,
                            next_index,
                            block_type,
                            line.bbox,
                            text=line.text,
                            font_size=round(line.font_size, 2),
                        )
                    )
                    next_index += 1
                plain_text = " ".join(line.text for line in lines).strip()
                text_health = _text_layer_health(
                    plain_text,
                    page_width=page_width,
                    page_height=page_height,
                    block_count=len(lines),
                    image_count=image_count,
                )
                render_asset_id = None
                page_bytes = None
                try:
                    rendered = page.to_image(resolution=160, antialias=True)
                    render_buffer = io.BytesIO()
                    rendered.original.convert("RGB").save(
                        render_buffer,
                        format="PNG",
                    )
                    page_bytes = render_buffer.getvalue()
                    render_asset_id = f"p{page_index}-page"
                    assets.append(
                        DocumentAsset(
                            asset_id=render_asset_id,
                            filename=f"{render_asset_id}.png",
                            content=page_bytes,
                            mime_type="image/png",
                            kind="page",
                            page_number=page_index,
                            bbox=[0, 0, page_width, page_height],
                        )
                    )
                except Exception:
                    pass
                ocr_result = None
                ocr_quality = None
                scan_candidate = bool(
                    max_image_coverage >= 0.42
                    and text_health["needs_ocr"]
                )
                if scan_candidate:
                    _mark_scan_background_images(
                        elements,
                        page_width=page_width,
                        page_height=page_height,
                    )
                if (
                    (
                        scan_candidate
                        or (
                            force_ocr_pages is not None
                            and page_index in force_ocr_pages
                        )
                    )
                    and page_bytes
                    and (force_ocr_pages is None or page_index in force_ocr_pages)
                ):
                    ocr_result = _ocr_page_image(page_bytes)
                if ocr_result is None and scan_candidate:
                    elements.append(
                        _block(
                            page_index,
                            next_index,
                            "unknown",
                            [0, 0, page_width, page_height],
                            text=f"⟦SCANNED_PAGE:{page_index}: OCR REQUIRED⟧",
                            source="ocr_unavailable",
                            confidence=0.0,
                            needs_review=True,
                        )
                    )
                    next_index += 1
                elif ocr_result is not None:
                    ocr_engines.add(str(ocr_result["engine"]))
                    ocr_quality = _ocr_quality_report(
                        ocr_result,
                        page_width=page_width,
                        page_height=page_height,
                    )
                    if not ocr_quality["complete"]:
                        low_confidence_pages.append(page_index)
                    ocr_blocks = _ocr_result_blocks(
                        page_number=page_index,
                        result=ocr_result,
                        page_width=page_width,
                        page_height=page_height,
                        start_index=next_index,
                        needs_review=not ocr_quality["complete"],
                    )
                    elements.extend(ocr_blocks)
                    next_index += len(ocr_blocks)
                elements = [
                    _clip_block_to_page(
                        block,
                        page_width=page_width,
                        page_height=page_height,
                    )
                    for block in elements
                ]
                elements = [
                    _decorate_block(block, page_width=page_width)
                    for block in elements
                ]
                formula_index = 0
                for block in elements:
                    if block.get("type") != "equation":
                        continue
                    formula_index += 1
                    try:
                        crop = page.crop(
                            (
                                block["bbox"][0],
                                page_height - block["bbox"][3],
                                block["bbox"][2],
                                page_height - block["bbox"][1],
                            )
                        )
                        formula_image = crop.to_image(
                            resolution=200,
                            antialias=True,
                        ).original
                        output = io.BytesIO()
                        formula_image.convert("RGB").save(
                            output,
                            format="PNG",
                        )
                        formula_asset_id, _created = _append_deduped_image_asset(
                            assets,
                            asset_ids_by_hash,
                            content=output.getvalue(),
                            filename_hint=f"equation-{formula_index}.png",
                            mime_type="image/png",
                            kind="equation",
                            page_number=page_index,
                            bbox=block["bbox"],
                        )
                        block["asset_id"] = formula_asset_id
                        block["image_occurrence_id"] = (
                            f"p{page_index}_occ_equation_{formula_index}"
                        )
                        block["source_image_available"] = True
                        block["needs_review"] = not bool(
                            block.get("raw_structure")
                        )
                    except Exception:
                        block["source_image_available"] = False
                        block["needs_review"] = True
                _associate_captions(elements, page_width)
                ordered, layout_name, layout_info = _order_page_elements(
                    elements,
                    page_width,
                )
                for order, block in enumerate(ordered):
                    block["reading_order"] = order
                page_text = _page_text(ordered)
                page_payload = {
                    "page_number": page_index,
                    "page_width": round(page_width, 2),
                    "page_height": round(page_height, 2),
                    "width": round(page_width, 2),
                    "height": round(page_height, 2),
                    "bbox_origin": "bottom_left",
                    "coordinate_schema_version": 2,
                    "rotation": _normalized_rotation(
                        getattr(page, "rotation", 0)
                    ),
                    "crop_box": [
                        round(float(item), 2)
                        for item in getattr(page, "bbox", (0, 0, page_width, page_height))
                    ],
                    "source_bbox_origin": "top_left",
                    "layout": layout_name,
                    "layout_info": layout_info,
                    "blocks": ordered,
                    "text": page_text,
                    "text_layer": text_health,
                    "scan_candidate": scan_candidate,
                    "max_image_coverage": round(max_image_coverage, 4),
                    "render_asset_id": render_asset_id,
                    "ocr": {
                        "status": (
                            "recognized"
                            if ocr_result
                            and page_index not in low_confidence_pages
                            else "low_confidence"
                            if page_index in low_confidence_pages
                            else "not_required"
                            if not scan_candidate
                            else "unavailable"
                        ),
                        "executed": ocr_result is not None,
                        "confidence": (
                            ocr_result["confidence"]
                            if ocr_result
                            else None
                        ),
                        "preprocessing": (
                            ocr_result.get("preprocessing")
                            if ocr_result
                            else None
                        ),
                        "quality": (
                            ocr_quality if ocr_result else None
                        ),
                    },
                }
                page_payload["quality"] = _page_quality_report(page_payload)
                pages.append(page_payload)
                page_texts.append(page_text)
            _mark_repeated_marginalia(pages)
            _mark_repeated_decorative_images(pages)
            _enrich_figure_relationships(pages)
            image_filter = classify_document_images(pages)
            for page in pages:
                page["quality"] = _page_quality_report(page)
            metadata = document.metadata or {}
            title = str(metadata.get("Title") or metadata.get("title") or "")
            layout = {
                "schema_version": 1,
                "coordinate_schema_version": 2,
                "bbox_origin": "bottom_left",
                "parser": "pdfplumber-layout",
                "file_type": "pdf",
                "page_count": len(document.pages),
                "pages": pages,
                "image_filter": image_filter,
                "quality": _document_quality_report(pages),
                "ocr": {
                    "engine": (
                        ",".join(sorted(ocr_engines))
                        if ocr_engines
                        else None
                    ),
                    "available": bool(ocr_engines),
                    "low_confidence_pages": low_confidence_pages,
                    "requires_reprocess": bool(low_confidence_pages),
                },
                "warnings": [],
            }
            return (
                "\n\n".join(page_texts),
                len(document.pages),
                title,
                layout,
                assets,
            )
    except LiteratureInputError:
        raise
    except Exception as exc:
        raise LiteratureInputError("PDF 文件损坏或无法读取") from exc


def _load_pdfplumber() -> Any | None:
    try:
        import pdfplumber

        return pdfplumber
    except (ImportError, OSError):
        return None


def _extract_pdf_pymupdf(
    content: bytes,
    module: Any,
    *,
    force_ocr_pages: set[int] | None = None,
) -> tuple[str, int, str, dict[str, Any], list[DocumentAsset]]:
    try:
        document = module.open(stream=content, filetype="pdf")
    except Exception as exc:
        raise LiteratureInputError("PDF 文件损坏或无法读取") from exc
    if document.needs_pass:
        raise LiteratureInputError("暂不支持加密 PDF，请先解除密码保护")
    if len(document) > MAX_PDF_PAGES:
        raise LiteratureInputError(f"PDF 最多支持 {MAX_PDF_PAGES} 页")
    pages: list[dict[str, Any]] = []
    assets: list[DocumentAsset] = []
    asset_ids_by_hash: dict[str, str] = {}
    page_texts: list[str] = []
    low_confidence_pages: list[int] = []
    ocr_available = False
    ocr_engines: set[str] = set()
    try:
        for page_index, page in enumerate(document, start=1):
            page_width = float(page.rect.width)
            page_height = float(page.rect.height)
            page_rotation = _normalized_rotation(getattr(page, "rotation", 0))
            page_dict = page.get_text("dict")
            elements: list[dict[str, Any]] = []
            next_index = 1
            image_count = 0
            max_image_coverage = 0.0
            text_blocks: list[dict[str, Any]] = []
            for raw_block in page_dict.get("blocks", []):
                bbox = _flip_vertical_box(
                    raw_block.get("bbox", [0, 0, 0, 0]),
                    page_height=page_height,
                )
                if raw_block.get("type") == 0:
                    # A text block can contain separate physical columns on the
                    # same visual baseline. Keep every line's own geometry so
                    # the column ordering pass does not collapse them into one
                    # full-width row.
                    for raw_line in raw_block.get("lines", []):
                        text = "".join(
                            str(span.get("text", ""))
                            for span in raw_line.get("spans", [])
                        ).strip()
                        if not text:
                            continue
                        font_size = max(
                            (
                                float(span.get("size", 11))
                                for span in raw_line.get("spans", [])
                            ),
                            default=11.0,
                        )
                        text_blocks.append(
                            {
                                "text": text,
                                "bbox": _flip_vertical_box(
                                    raw_line.get("bbox", bbox),
                                    page_height=page_height,
                                ),
                                "font_size": font_size,
                            }
                        )
                elif raw_block.get("type") == 1 and raw_block.get("image"):
                    image_count += 1
                    max_image_coverage = max(
                        max_image_coverage,
                        max(0.0, (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]))
                        / max(1.0, page_width * page_height),
                    )
                    extension = "." + str(raw_block.get("ext") or "png").lstrip(".")
                    asset_id, _created = _append_deduped_image_asset(
                        assets,
                        asset_ids_by_hash,
                        content=bytes(raw_block["image"]),
                        filename_hint=f"image-{image_count}{extension}",
                        mime_type=(
                            mimetypes.guess_type(f"x{extension}")[0]
                            or "image/png"
                        ),
                        kind="image",
                        page_number=page_index,
                        bbox=bbox,
                    )
                    elements.append(
                        _block(
                            page_index,
                            next_index,
                            "image",
                            bbox,
                            asset_id=asset_id,
                            image_occurrence_id=(
                                f"p{page_index}_occ_image_{image_count}"
                            ),
                            placement="embedded",
                        )
                    )
                    next_index += 1

            table_boxes: list[list[float]] = []
            try:
                tables = page.find_tables()
                for table in tables.tables:
                    rows = [
                        [str(cell or "").strip() for cell in row]
                        for row in table.extract()
                    ]
                    bbox = _flip_vertical_box(
                        table.bbox,
                        page_height=page_height,
                    )
                    table_boxes.append(bbox)
                    elements.append(
                        _block(
                            page_index,
                            next_index,
                            "table",
                            bbox,
                            rows=rows,
                            cell_spans=_pymupdf_table_spans(table),
                            text="\n".join(" | ".join(row) for row in rows),
                        )
                    )
                    next_index += 1
            except Exception:
                pass

            text_tables, consumed_text_ids = _detect_aligned_text_tables(text_blocks)
            for table in text_tables:
                table_box = table["bbox"]
                table_boxes.append(table_box)
                elements.append(
                    _block(
                        page_index,
                        next_index,
                        "table",
                        table_box,
                        rows=table["rows"],
                        text=table["text"],
                        source="aligned_text_detector",
                    )
                )
                next_index += 1
            if consumed_text_ids:
                text_blocks = [
                    item for item in text_blocks if id(item) not in consumed_text_ids
                ]

            max_font = max(
                (float(item["font_size"]) for item in text_blocks),
                default=11.0,
            )
            for raw_text in text_blocks:
                center = _bbox_center(raw_text["bbox"])
                if any(
                    box[0] <= center[0] <= box[2]
                    and box[1] <= center[1] <= box[3]
                    for box in table_boxes
                ):
                    continue
                block_type = _classify_text_block(
                    raw_text["text"],
                    raw_text["bbox"],
                    page_number=page_index,
                    page_width=page_width,
                    page_height=page_height,
                    font_size=raw_text["font_size"],
                    max_font_size=max_font,
                )
                if (
                    block_type != "page_number"
                    and raw_text["bbox"][3] <= page_height * 0.055
                ):
                    block_type = "footer"
                elif (
                    block_type != "page_number"
                    and raw_text["bbox"][1] >= page_height * 0.94
                ):
                    block_type = "header"
                elements.append(
                    _block(
                        page_index,
                        next_index,
                        block_type,
                        raw_text["bbox"],
                        text=raw_text["text"],
                        font_size=round(raw_text["font_size"], 2),
                    )
                )
                next_index += 1

            raster_page = page.get_pixmap(
                matrix=module.Matrix(1.5, 0, 0, 1.5, 0, 0),
                alpha=False,
            )
            page_bytes = raster_page.tobytes("png")
            page_asset_id = f"p{page_index}-page"
            assets.append(
                DocumentAsset(
                    asset_id=page_asset_id,
                    filename=f"{page_asset_id}.png",
                    content=page_bytes,
                    mime_type="image/png",
                    kind="page",
                    page_number=page_index,
                    bbox=[0, 0, page_width, page_height],
                )
            )
            page_plain = page.get_text("text").strip()
            text_health = _text_layer_health(
                page_plain,
                page_width=page_width,
                page_height=page_height,
                block_count=len(text_blocks),
                image_count=image_count,
            )
            ocr_result = None
            ocr_quality = None
            scan_candidate = bool(
                max_image_coverage >= 0.42
                and text_health["needs_ocr"]
            )
            if scan_candidate:
                _mark_scan_background_images(
                    elements,
                    page_width=page_width,
                    page_height=page_height,
                )
            if (
                (
                    scan_candidate
                    or (
                        force_ocr_pages is not None
                        and page_index in force_ocr_pages
                    )
                )
                and (force_ocr_pages is None or page_index in force_ocr_pages)
            ):
                ocr_result = _ocr_page_image(page_bytes)
                if ocr_result is None and scan_candidate:
                    elements.append(
                        _block(
                            page_index,
                            next_index,
                            "text",
                            [0, 0, page_width, page_height],
                            text=f"⟦SCANNED_PAGE:{page_index}: OCR engine unavailable⟧",
                            ocr_status="unavailable",
                            source="ocr_unavailable",
                            needs_review=True,
                            confidence=0.0,
                        )
                    )
                    next_index += 1
                else:
                    ocr_available = True
                    ocr_engines.add(str(ocr_result["engine"]))
                    ocr_quality = _ocr_quality_report(
                        ocr_result,
                        page_width=page_width,
                        page_height=page_height,
                    )
                    if not ocr_quality["complete"]:
                        low_confidence_pages.append(page_index)
                    ocr_blocks = _ocr_result_blocks(
                        page_number=page_index,
                        result=ocr_result,
                        page_width=page_width,
                        page_height=page_height,
                        start_index=next_index,
                        needs_review=not ocr_quality["complete"],
                    )
                    elements.extend(ocr_blocks)
                    next_index += len(ocr_blocks)
            elements = [
                _clip_block_to_page(
                    block,
                    page_width=page_width,
                    page_height=page_height,
                )
                for block in elements
            ]
            elements = [
                _decorate_block(block, page_width=page_width)
                for block in elements
            ]
            formula_index = 0
            for block in elements:
                if block.get("type") != "equation":
                    continue
                formula_index += 1
                try:
                    clip = module.Rect(
                        *_flip_vertical_box(
                            block["bbox"],
                            page_height=page_height,
                        )
                    )
                    formula_pixmap = page.get_pixmap(
                        clip=clip,
                        matrix=module.Matrix(2, 0, 0, 2, 0, 0),
                        alpha=False,
                    )
                    formula_asset_id, _created = _append_deduped_image_asset(
                        assets,
                        asset_ids_by_hash,
                        content=formula_pixmap.tobytes("png"),
                        filename_hint=f"equation-{formula_index}.png",
                        mime_type="image/png",
                        kind="equation",
                        page_number=page_index,
                        bbox=block["bbox"],
                    )
                    block["asset_id"] = formula_asset_id
                    block["image_occurrence_id"] = (
                        f"p{page_index}_occ_equation_{formula_index}"
                    )
                    block["source_image_available"] = True
                    # Formula text extracted from PDF operators must be checked
                    # against the cropped source image before it is trusted.
                    block["needs_review"] = True
                except Exception:
                    block["source_image_available"] = False
                    block["needs_review"] = True
            _associate_captions(elements, page_width)
            ordered, layout_name, layout_info = _order_page_elements(
                elements,
                page_width,
            )
            for order, block in enumerate(ordered):
                block["reading_order"] = order
            page_text = _page_text(ordered)
            page = {
                "page_number": page_index,
                "page_width": round(page_width, 2),
                "page_height": round(page_height, 2),
                "width": round(page_width, 2),
                "height": round(page_height, 2),
                "bbox_origin": "bottom_left",
                "coordinate_schema_version": 2,
                "rotation": page_rotation,
                "crop_box": [
                    round(float(page.rect.x0), 2),
                    round(float(page.rect.y0), 2),
                    round(float(page.rect.x1), 2),
                    round(float(page.rect.y1), 2),
                ],
                "source_bbox_origin": "top_left",
                "layout": layout_name,
                "layout_info": layout_info,
                "blocks": ordered,
                "text": page_text,
                "text_layer": text_health,
                "scan_candidate": scan_candidate,
                "max_image_coverage": round(max_image_coverage, 4),
                "render_asset_id": page_asset_id,
                "ocr": {
                    "status": (
                        "recognized"
                        if ocr_result
                        and page_index not in low_confidence_pages
                        else "low_confidence"
                        if page_index in low_confidence_pages
                        else "not_required"
                        if not scan_candidate
                        else "unavailable"
                    ),
                    "executed": ocr_result is not None,
                    "confidence": (
                        ocr_result["confidence"]
                        if ocr_result
                        else None
                    ),
                    "source_asset_id": page_asset_id,
                    "preprocessing": (
                        ocr_result.get("preprocessing")
                        if ocr_result
                        else None
                    ),
                    "quality": (
                        ocr_quality if ocr_result else None
                    ),
                },
            }
            page["quality"] = _page_quality_report(page)
            pages.append(page)
            page_texts.append(page_text)
        metadata = document.metadata or {}
        title = str(metadata.get("title") or "").strip()
        _mark_repeated_marginalia(pages)
        _mark_repeated_decorative_images(pages)
        _enrich_figure_relationships(pages)
        image_filter = classify_document_images(pages)
        for page in pages:
            page["quality"] = _page_quality_report(page)
        layout = {
            "schema_version": 1,
            "coordinate_schema_version": 2,
            "bbox_origin": "bottom_left",
            "parser": "pymupdf-layout",
            "file_type": "pdf",
            "page_count": len(document),
            "pages": pages,
            "image_filter": image_filter,
            "quality": _document_quality_report(pages),
            "ocr": {
                "engine": (
                    ",".join(sorted(ocr_engines)) if ocr_engines else None
                ),
                "available": ocr_available,
                "low_confidence_pages": low_confidence_pages,
                "requires_reprocess": bool(low_confidence_pages),
            },
            "warnings": [],
        }
        return "\n\n".join(page_texts), len(document), title, layout, assets
    finally:
        document.close()


def _extract_pdf(
    content: bytes,
    *,
    force_ocr_pages: set[int] | None = None,
) -> tuple[str, int, str, dict[str, Any], list[DocumentAsset]]:
    module = _load_pymupdf()
    if module is not None:
        return _extract_pdf_pymupdf(
            content,
            module,
            force_ocr_pages=force_ocr_pages,
        )
    if _load_pdfplumber() is not None:
        return _extract_pdf_pdfplumber(
            content,
            force_ocr_pages=force_ocr_pages,
        )
    return _extract_pdf_pypdf(
        content,
        force_ocr_pages=force_ocr_pages,
    )


def _region_image(
    content: bytes,
    *,
    page_number: int,
    bbox: list[float],
) -> tuple[bytes, list[float]]:
    module = _load_pymupdf()
    if module is not None:
        document = module.open(stream=content, filetype="pdf")
        try:
            page = document.load_page(page_number - 1)
            rect = module.Rect(
                *_flip_vertical_box(
                    bbox,
                    page_height=float(page.rect.height),
                )
            ) & page.rect
            pixmap = page.get_pixmap(
                clip=rect,
                matrix=module.Matrix(2.5, 0, 0, 2.5, 0, 0),
                alpha=False,
            )
            return pixmap.tobytes("png"), _flip_vertical_box(
                [
                    float(rect.x0),
                    float(rect.y0),
                    float(rect.x1),
                    float(rect.y1),
                ],
                page_height=float(page.rect.height),
            )
        finally:
            document.close()
    try:
        import pdfplumber

        with pdfplumber.open(io.BytesIO(content)) as document:
            page = document.pages[page_number - 1]
            top = float(page.height - bbox[3])
            bottom = float(page.height - bbox[1])
            cropped = page.crop(
                (bbox[0], top, bbox[2], bottom)
            )
            image = cropped.to_image(resolution=220, antialias=True).original
            output = io.BytesIO()
            image.convert("RGB").save(output, format="PNG")
            return output.getvalue(), [
                float(bbox[0]),
                float(bbox[1]),
                float(bbox[2]),
                float(bbox[3]),
            ]
    except Exception:
        pass
    from PIL import Image
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    page = reader.pages[page_number - 1]
    if not page.images:
        raise LiteratureInputError("该页面没有可用于局部 OCR 的图像")
    source_image = max(page.images, key=lambda item: len(item.data))
    with Image.open(io.BytesIO(source_image.data)) as image:
        width, height = image.size
        page_width = float(page.mediabox.width)
        page_height = float(page.mediabox.height)
        left = round(bbox[0] / page_width * width)
        right = round(bbox[2] / page_width * width)
        top = round((page_height - bbox[3]) / page_height * height)
        bottom = round((page_height - bbox[1]) / page_height * height)
        crop = image.convert("RGB").crop(
            (max(0, left), max(0, top), min(width, right), min(height, bottom))
        )
        output = io.BytesIO()
        crop.save(output, format="PNG")
        return output.getvalue(), list(bbox)


def ocr_pdf_region(
    content: bytes,
    *,
    page_number: int,
    bbox: list[float],
) -> dict[str, Any]:
    region_bytes, effective_bbox = _region_image(
        content,
        page_number=page_number,
        bbox=bbox,
    )
    ocr_result = _ocr_page_image(region_bytes)
    if ocr_result is None:
        raise LiteratureInputError("OCR 引擎不可用或局部区域没有识别结果")
    image_width = max(1, int(ocr_result["image_width"]))
    image_height = max(1, int(ocr_result["image_height"]))
    region_width = max(1.0, effective_bbox[2] - effective_bbox[0])
    region_height = max(1.0, effective_bbox[3] - effective_bbox[1])
    words = []
    for word in ocr_result["words"]:
        translated = dict(word)
        translated["bbox"] = [
            round(
                effective_bbox[0]
                + float(word["left"]) / image_width * region_width,
                2,
            ),
            round(
                effective_bbox[3]
                - (
                    float(word["top"]) + float(word["height"])
                )
                / image_height
                * region_height,
                2,
            ),
            round(
                effective_bbox[0]
                + (
                    float(word["left"]) + float(word["width"])
                )
                / image_width
                * region_width,
                2,
            ),
            round(
                effective_bbox[3]
                - float(word["top"]) / image_height * region_height,
                2,
            ),
        ]
        words.append(translated)
    raw_confidence = ocr_result.get("confidence")
    confidence = (
        float(raw_confidence)
        if raw_confidence is not None
        else None
    )
    block = _block(
        page_number,
        900_000,
        "paragraph",
        effective_bbox,
        text=ocr_result["text"],
        source="ocr_region",
        confidence=confidence if confidence is not None else 0.0,
        needs_review=(
            confidence is None
            or confidence < OCR_LOW_CONFIDENCE / 100
        ),
        ocr_confidence=confidence,
        ocr_confidence_available=confidence is not None,
        ocr_words=words,
        ocr_region=True,
        engine=ocr_result["engine"],
        preprocessing=ocr_result.get("preprocessing"),
    )
    if confidence is None:
        block["confidence"] = None
    return {
        "page_number": page_number,
        "block": block,
        "confidence": confidence,
        "needs_review": (
            confidence is None
            or confidence < OCR_LOW_CONFIDENCE / 100
        ),
        "engine": ocr_result["engine"],
    }


def reparse_pdf_page(
    content: bytes,
    *,
    page_number: int,
) -> tuple[dict[str, Any], list[DocumentAsset], dict[str, Any]]:
    text, _page_count, _title, layout, assets = _extract_pdf(
        content,
        force_ocr_pages={page_number},
    )
    page = next(
        (
            item
            for item in layout.get("pages", [])
            if int(item["page_number"]) == page_number
        ),
        None,
    )
    if page is None:
        raise LiteratureInputError("重新解析的页码不存在")
    del text
    return page, assets, layout


def merge_ocr_region_into_page(
    page: dict[str, Any],
    region: dict[str, Any],
) -> dict[str, Any]:
    region_block = region["block"]
    region_bbox = region_block["bbox"]

    def substantial_overlap(block: dict[str, Any]) -> bool:
        bbox = block.get("bbox") or [0, 0, 0, 0]
        left = max(region_bbox[0], bbox[0])
        top = max(region_bbox[1], bbox[1])
        right = min(region_bbox[2], bbox[2])
        bottom = min(region_bbox[3], bbox[3])
        intersection = max(0.0, right - left) * max(0.0, bottom - top)
        source_area = max(
            1.0,
            (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]),
        )
        return intersection / source_area >= 0.5

    elements = [
        block
        for block in page.get("blocks", [])
        if not (
            block.get("source") in {"ocr", "ocr_region"}
            and substantial_overlap(block)
        )
    ]
    region_block["block_id"] = (
        f"p{page.get('page_number', 1)}_b"
        f"{max(900_000, len(elements) + 1)}"
    )
    region_block["column"] = "full"
    elements.append(region_block)
    page_width = float(page.get("page_width") or page.get("width") or 1)
    ordered, layout_name, layout_info = _order_page_elements(
        elements,
        page_width,
    )
    for order, block in enumerate(ordered):
        block["reading_order"] = order
    page["blocks"] = ordered
    page["layout"] = layout_name
    page["layout_info"] = layout_info
    page["text"] = _page_text(ordered)
    page["quality"] = _page_quality_report(page)
    return page


def _docx_paragraph_formula(paragraph: Any) -> str:
    try:
        nodes = paragraph._p.xpath(".//m:oMath")
    except Exception:
        return ""
    values: list[str] = []
    for node in nodes:
        values.extend(
            str(item.text or "")
            for item in node.xpath(".//m:t")
            if str(item.text or "").strip()
        )
    return " ".join(values).strip()


def _extract_docx(
    content: bytes,
) -> tuple[str, int, str, dict[str, Any], list[DocumentAsset]]:
    try:
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph
        from docx.oxml.ns import qn
    except ImportError as exc:
        raise LiteratureInputError("当前环境缺少 DOCX 解析组件") from exc
    try:
        document = Document(io.BytesIO(content))
        blocks: list[dict[str, Any]] = []
        assets: list[DocumentAsset] = []
        asset_ids_by_hash: dict[str, str] = {}
        next_index = 1
        image_count = 0
        sequence = 0
        headers: list[str] = []
        footers: list[str] = []
        for section in document.sections:
            headers.extend(
                paragraph.text.strip()
                for paragraph in section.header.paragraphs
                if paragraph.text.strip()
            )
            footers.extend(
                paragraph.text.strip()
                for paragraph in section.footer.paragraphs
                if paragraph.text.strip()
            )
        for child in document.element.body.iterchildren():
            if child.tag == qn("w:p"):
                paragraph = Paragraph(child, document)
                text = paragraph.text.strip()
                sequence += 1
                if text:
                    style_name = str(paragraph.style.name or "").casefold()
                    block_type = (
                        "heading"
                        if "heading" in style_name or "标题" in style_name
                        else "caption"
                        if CAPTION_RE.match(text)
                        else "text"
                    )
                    blocks.append(
                        _block(
                            1,
                            next_index,
                            block_type,
                            [0, sequence, 0, sequence],
                            text=text,
                            sequence=sequence,
                        )
                    )
                    next_index += 1
                formula = _docx_paragraph_formula(paragraph)
                if formula:
                    blocks.append(
                        _block(
                            1,
                            next_index,
                            "formula",
                            [0, sequence, 0, sequence],
                            text=formula,
                            sequence=sequence,
                        )
                    )
                    next_index += 1
                for blip_index, blip in enumerate(
                    child.xpath(".//a:blip"),
                    start=1,
                ):
                    relation_id = blip.get(qn("r:embed"))
                    if not relation_id:
                        continue
                    part = document.part.related_parts.get(relation_id)
                    if part is None or not hasattr(part, "blob"):
                        continue
                    image_count += 1
                    extension = Path(str(getattr(part, "partname", ""))).suffix or ".bin"
                    mime_type = (
                        getattr(part, "content_type", None)
                        or mimetypes.guess_type(f"x{extension}")[0]
                        or "application/octet-stream"
                    )
                    placement = (
                        "floating"
                        if blip.xpath("ancestor::wp:anchor")
                        else "inline"
                        if blip.xpath("ancestor::wp:inline")
                        else "embedded"
                    )
                    asset_id, _created = _append_deduped_image_asset(
                        assets,
                        asset_ids_by_hash,
                        content=bytes(part.blob),
                        filename_hint=f"image-{image_count}{extension}",
                        mime_type=mime_type,
                        kind="image",
                        page_number=1,
                        bbox=None,
                        placement=placement,
                        relationship_id=relation_id,
                    )
                    blocks.append(
                        _block(
                            1,
                            next_index,
                            "image",
                            [0, sequence, 0, sequence],
                            asset_id=asset_id,
                            sequence=sequence,
                            image_occurrence_id=(
                                f"docx_p1_occ_{sequence}_{blip_index}"
                            ),
                            placement=placement,
                            relationship_id=relation_id,
                            paragraph_index=sequence,
                        )
                    )
                    next_index += 1
            elif child.tag == qn("w:tbl"):
                table = Table(child, document)
                rows: list[list[str]] = []
                cell_images: list[dict[str, Any]] = []
                for row_index, row in enumerate(table.rows):
                    row_text: list[str] = []
                    for column_index, cell in enumerate(row.cells):
                        cell_text = cell.text.strip()
                        image_ids: list[str] = []
                        for blip_index, blip in enumerate(
                            cell._tc.xpath(".//a:blip"),
                            start=1,
                        ):
                            relation_id = blip.get(qn("r:embed"))
                            if not relation_id:
                                continue
                            part = document.part.related_parts.get(relation_id)
                            if part is None or not hasattr(part, "blob"):
                                continue
                            image_count += 1
                            extension = (
                                Path(str(getattr(part, "partname", ""))).suffix
                                or ".bin"
                            )
                            mime_type = (
                                getattr(part, "content_type", None)
                                or mimetypes.guess_type(f"x{extension}")[0]
                                or "application/octet-stream"
                            )
                            placement = (
                                "floating"
                                if blip.xpath("ancestor::wp:anchor")
                                else "inline"
                                if blip.xpath("ancestor::wp:inline")
                                else "embedded"
                            )
                            asset_id, _created = _append_deduped_image_asset(
                                assets,
                                asset_ids_by_hash,
                                content=bytes(part.blob),
                                filename_hint=f"image-{image_count}{extension}",
                                mime_type=mime_type,
                                kind="image",
                                page_number=1,
                                bbox=None,
                                placement=placement,
                                relationship_id=relation_id,
                            )
                            image_ids.append(asset_id)
                            cell_images.append(
                                {
                                    "row": row_index,
                                    "column": column_index,
                                    "asset_id": asset_id,
                                    "image_occurrence_id": (
                                        f"docx_p1_cell_{row_index}_"
                                        f"{column_index}_{blip_index}"
                                    ),
                                    "placement": placement,
                                    "relationship_id": relation_id,
                                }
                            )
                        if image_ids:
                            placeholders = " ".join(
                                f"⟦IMAGE:{asset_id}⟧"
                                for asset_id in image_ids
                            )
                            cell_text = f"{cell_text} {placeholders}".strip()
                        row_text.append(cell_text)
                    rows.append(row_text)
                sequence += 1
                blocks.append(
                    _block(
                        1,
                        next_index,
                        "table",
                        [0, sequence, 0, sequence],
                        rows=rows,
                        cell_images=cell_images,
                        text="\n".join(" | ".join(row) for row in rows),
                        sequence=sequence,
                    )
                )
                next_index += 1
        if headers:
            blocks.insert(
                0,
                _block(1, next_index, "header", [0, 0, 0, 0], text="\n".join(headers)),
            )
            next_index += 1
        if footers:
            blocks.append(
                _block(1, next_index, "footer", [0, 0, 0, 0], text="\n".join(footers))
            )
        blocks = [
            _decorate_block(block, page_width=612)
            for block in blocks
        ]
        _associate_captions(blocks, 612)
        for order, block in enumerate(blocks):
            block["reading_order"] = order
        page_text = _page_text(blocks)
        title = ""
        if document.core_properties.title:
            title = str(document.core_properties.title).strip()
        if not title:
            title = next(
                (
                    str(block["text"])
                    for block in blocks
                    if block.get("type") == "heading"
                ),
                "",
            )
        page_payload = {
            "page_number": 1,
            "page_width": 612,
            "page_height": 792,
            "width": 612,
            "height": 792,
            "layout": "single_column",
            "layout_info": {
                "detected_column_count": 1,
                "band_count": 1,
                "bands": [],
                "left_margin": 0,
                "right_margin_ratio": 0,
                "minimum_gutter": None,
                "column_bounds": [],
                "full_span_block_ids": [
                    block["block_id"] for block in blocks
                ],
            },
            "blocks": blocks,
            "text": page_text,
            "text_layer": {
                "char_count": len(page_text),
                "needs_ocr": False,
                "issues": [],
            },
            "ocr": {
                "status": "not_required",
                "executed": False,
                "confidence": None,
            },
        }
        _enrich_figure_relationships([page_payload])
        image_filter = classify_document_images([page_payload])
        page_payload["quality"] = _page_quality_report(page_payload)
        layout = {
            "schema_version": 1,
            "parser": "python-docx-ordered-blocks",
            "file_type": "docx",
            "page_count": 1,
            "pages": [page_payload],
            "image_filter": image_filter,
            "quality": _document_quality_report([page_payload]),
            "ocr": {
                "engine": None,
                "available": False,
                "low_confidence_pages": [],
                "requires_reprocess": False,
            },
            "warnings": [],
        }
        return page_text, 1, title, layout, assets
    except LiteratureInputError:
        raise
    except Exception as exc:
        raise LiteratureInputError("DOCX 文件损坏或无法读取") from exc


def _extract_html(content: bytes) -> str:
    parser = _HTMLTextExtractor()
    parser.feed(_decode_text(content))
    return parser.text()


def _markdown_content_and_title(raw_text: str) -> tuple[str, str]:
    """Convert common Markdown structure to readable plain text.

    Literature files are often exported as Markdown with a leading H1. Keep the
    heading text but remove presentation markers so the reader does not show a
    literal ``#`` and can use the H1 as the paper title.
    """
    title = ""
    lines: list[str] = []
    in_fence = False
    for raw_line in raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw_line.strip().startswith("```"):
            in_fence = not in_fence
            lines.append(raw_line)
            continue
        if in_fence:
            lines.append(raw_line)
            continue
        heading = re.match(r"^\s*(#{1,6})\s+(.+?)\s*#*\s*$", raw_line)
        if heading:
            heading_text = heading.group(2).strip()
            if len(heading.group(1)) == 1 and not title:
                title = heading_text
            lines.append(heading_text)
            continue
        bullet = re.match(r"^\s*[-*+]\s+(.+)$", raw_line)
        if bullet:
            lines.append(f"• {bullet.group(1).strip()}")
            continue
        lines.append(raw_line)
    return "\n".join(lines), title


def _plain_layout(text: str, file_type: str) -> dict[str, Any]:
    blocks = []
    for index, paragraph in enumerate(
        (item.strip() for item in text.split("\n\n") if item.strip()),
        start=1,
    ):
        blocks.append(
            _block(
                1,
                index,
                "heading" if _heading_kind(paragraph) else "text",
                [0, -index, 0, -index],
                text=paragraph,
                sequence=index,
            )
        )
    blocks = [
        _decorate_block(block, page_width=0)
        for block in blocks
    ]
    for order, block in enumerate(blocks):
        block["reading_order"] = order
    page = {
        "page_number": 1,
        "page_width": 0,
        "page_height": 0,
        "width": 0,
        "height": 0,
        "layout": "single_column",
        "layout_info": {
            "detected_column_count": 1,
            "band_count": 1,
            "bands": [],
        },
        "blocks": blocks,
        "text": text,
        "text_layer": {
            "char_count": len(text),
            "needs_ocr": False,
            "issues": [],
        },
        "ocr": {
            "status": "not_required",
            "executed": False,
            "confidence": None,
        },
    }
    page["quality"] = _page_quality_report(page)
    return {
        "schema_version": 1,
        "parser": "plain-text",
        "file_type": file_type,
        "page_count": 1,
        "pages": [page],
        "quality": _document_quality_report([page]),
        "ocr": {
            "engine": None,
            "available": False,
            "low_confidence_pages": [],
            "requires_reprocess": False,
        },
        "warnings": [],
    }


def _fallback_pdf_layout(error: LiteratureInputError) -> dict[str, Any]:
    message = getattr(error, "message", None) or str(error)
    block = _block(
        1,
        1,
        "unknown",
        [0, 0, 0, 0],
        text=f"PDF 解析失败，请查看原始页面：{message}",
        source="parser_failed",
        confidence=0.0,
        needs_review=True,
        reading_order=0,
    )
    page = {
        "page_number": 1,
        "page_width": 0,
        "page_height": 0,
        "width": 0,
        "height": 0,
        "layout": "unknown",
        "layout_info": {"detected_column_count": 0, "band_count": 0},
        "blocks": [block],
        "text": block["text"],
        "text_layer": {
            "char_count": 0,
            "needs_ocr": False,
            "issues": ["pdf_parser_failed"],
        },
        "ocr": {
            "status": "not_attempted",
            "executed": False,
            "confidence": None,
        },
        "parse_failed": True,
    }
    page["quality"] = _page_quality_report(page)
    return {
        "schema_version": 1,
        "parser": "pdf-preserve-original-fallback",
        "file_type": "pdf",
        "page_count": 1,
        "pages": [page],
        "quality": _document_quality_report([page]),
        "ocr": {
            "engine": None,
            "available": False,
            "low_confidence_pages": [1],
            "requires_reprocess": True,
        },
        "warnings": [
            "PDF 结构化解析失败；原始文件已保留，可继续查看原页面并重新解析。"
        ],
        "parse_failed": True,
    }


def extract_local_paper(
    filename: str,
    content: bytes,
    *,
    force_ocr_pages: set[int] | None = None,
) -> ExtractedPaper:
    safe_name = Path(filename or "paper").name
    suffix = Path(safe_name).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        supported = "、".join(sorted(SUPPORTED_EXTENSIONS))
        raise LiteratureInputError(f"不支持的论文格式，可用格式：{supported}")
    if not content:
        raise LiteratureInputError("论文文件为空")
    if len(content) > MAX_UPLOAD_BYTES:
        raise LiteratureInputError("论文文件不能超过 20 MB")

    metadata_title = ""
    page_count = 1
    layout: dict[str, Any]
    assets: list[DocumentAsset]
    if suffix == ".pdf":
        try:
            raw_text, page_count, metadata_title, layout, assets = _extract_pdf(
                content,
                force_ocr_pages=force_ocr_pages,
            )
        except LiteratureInputError as exc:
            if not content.lstrip().startswith(b"%PDF"):
                raise
            layout = _fallback_pdf_layout(exc)
            page_count = 1
            raw_text = layout["pages"][0]["text"]
            assets = []
    elif suffix == ".docx":
        raw_text, page_count, metadata_title, layout, assets = _extract_docx(content)
    elif suffix in {".html", ".htm"}:
        raw_text = _extract_html(content)
        layout = _plain_layout(_normalize_text(raw_text), suffix.lstrip("."))
        assets = []
    elif suffix in {".md", ".markdown"}:
        raw_text, metadata_title = _markdown_content_and_title(
            _decode_text(content)
        )
        layout = _plain_layout(_normalize_text(raw_text), suffix.lstrip("."))
        assets = []
    else:
        raw_text = _decode_text(content)
        layout = _plain_layout(_normalize_text(raw_text), suffix.lstrip("."))
        assets = []
    text = _normalize_text(raw_text)
    ocr_pages = [
        page["page_number"]
        for page in layout.get("pages", [])
        if page.get("ocr", {}).get("status")
        in {"unavailable", "low_confidence", "recognized"}
    ]
    failed_ocr_pages = [
        page["page_number"]
        for page in layout.get("pages", [])
        if page.get("ocr", {}).get("status") in {"unavailable", "low_confidence"}
    ]
    has_visual_blocks = any(
        block.get("type") in {"image", "table", "equation"}
        for page in layout.get("pages", [])
        for block in page.get("blocks", [])
    )
    if (
        len(text) < 40
        and not ocr_pages
        and not layout.get("parse_failed")
        and not has_visual_blocks
    ):
        raise LiteratureInputError("没有提取到足够的正文")
    if len(text) < 40 and failed_ocr_pages:
        text = "\n\n".join(
            f"⟦SCANNED_PAGE:{page}: OCR REQUIRED⟧" for page in failed_ocr_pages
        )
        layout.setdefault("warnings", []).append(
            "扫描页未获得可信 OCR 文本；原图已保留，可重新识别"
        )
    title = metadata_title or Path(safe_name).stem.replace("_", " ").replace("-", " ")
    return ExtractedPaper(
        text=text,
        title=title[:300],
        page_count=max(1, page_count),
        file_type=suffix.lstrip("."),
        file_size=len(content),
        layout=layout,
        assets=tuple(assets),
    )


def layout_for_json(layout: dict[str, Any]) -> str:
    return json.dumps(layout, ensure_ascii=False, default=str)


def build_document_quality_report(
    layout: dict[str, Any],
) -> dict[str, Any]:
    return _document_quality_report(layout.get("pages", []))
