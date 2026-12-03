from __future__ import annotations

import base64
import binascii
import math
import re
import shutil
from pathlib import Path
from typing import Any

from app.config import Settings
from app.library.errors import (
    LibraryError,
    annotation_empty,
    annotation_not_found,
    document_not_found,
    invalid_anchor,
    invalid_base64,
    invalid_color,
    invalid_page_path,
    invalid_style,
    page_not_found,
    unsupported_format,
)
from app.library.extractor import extract_library_file
from app.library.store import LibraryStore
from app.retrieval.tokenizer import normalize_text, token_set

ANNOTATION_STYLES = {"note", "highlight", "bold"}
HIGHLIGHT_COLORS = ("#fbeaa8", "#cdeccd", "#cfe4fb", "#fbd6dc")
DEFAULT_HIGHLIGHT_COLOR = HIGHLIGHT_COLORS[0]


class LibraryService:
    def __init__(self, settings: Settings, store: LibraryStore) -> None:
        self.settings = settings
        self.store = store

    # ---------- 导入 ----------

    def ingest(
        self,
        owner_id: str,
        *,
        filename: str,
        kind: str,
        content_base64: str,
    ) -> dict[str, Any]:
        try:
            data = base64.b64decode(content_base64, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise invalid_base64() from exc

        safe_owner = owner_id.replace("/", "_").replace("\\", "_")
        resource_dir = self.settings.library_root / safe_owner / filename.replace("/", "_")
        created_dirs = not resource_dir.exists()
        resource_dir.mkdir(parents=True, exist_ok=True)
        try:
            parsed = extract_library_file(filename, data, resource_dir=resource_dir)
        except LibraryError:
            # 解析失败时清掉本次新建的空目录与半成品页面图，便于用户直接重试。
            if created_dirs:
                shutil.rmtree(resource_dir, ignore_errors=True)
            raise
        except Exception as exc:  # 兜底：解析器异常不该以 500 暴露给用户
            if created_dirs:
                shutil.rmtree(resource_dir, ignore_errors=True)
            raise unsupported_format(filename) from exc

        return self.store.create_document(
            owner_id,
            filename=filename,
            kind=kind,
            format=parsed["format"],
            page_count=parsed["page_count"],
            blocks=parsed["blocks"],
            page_images=[
                str((resource_dir / image).relative_to(self.settings.library_root))
                for image in parsed["page_images"]
            ],
            warnings=parsed["warnings"],
        )

    # ---------- 读取 ----------

    def list_documents(self, owner_id: str) -> list[dict[str, Any]]:
        return self.store.list_documents(owner_id)

    def get_document(self, owner_id: str, document_id: str) -> dict[str, Any]:
        document = self.store.get_document(owner_id, document_id)
        if document is None:
            raise document_not_found(document_id)
        return document

    def page_path(self, owner_id: str, document_id: str, page: int) -> Path:
        document = self.get_document(owner_id, document_id)
        prefix = f"page-{page:04d}.png"
        match = next(
            (item for item in document["page_images"] if item.endswith(prefix)),
            None,
        )
        if not match:
            raise page_not_found(document_id, page)
        path = (self.settings.library_root / match).resolve()
        root = self.settings.library_root.resolve()
        if path != root and root not in path.parents:
            raise invalid_page_path()
        return path

    def asset_path(self, owner_id: str, document_id: str, asset_name: str) -> Path:
        """文档内嵌插图（img-0001.png 之类）的落盘路径。"""
        document = self.get_document(owner_id, document_id)
        if (
            not asset_name
            or "/" in asset_name
            or "\\" in asset_name
            or asset_name.startswith(".")
        ):
            raise invalid_page_path()
        root = self.settings.library_root.resolve()
        folder = None
        for item in document.get("page_images") or []:
            folder = (self.settings.library_root / item).parent
            break
        if folder is None:
            safe_owner = owner_id.replace("/", "_").replace("\\", "_")
            folder = self.settings.library_root / safe_owner / document["filename"].replace("/", "_")
        path = (folder / asset_name).resolve()
        if path != root and root not in path.parents:
            raise invalid_page_path()
        if not path.exists():
            raise LibraryError(
                "asset_not_found",
                "图片不存在，可能已被清理",
                status_code=404,
                detail={"asset": asset_name},
            )
        return path

    def activity_summary(self, owner_id: str) -> dict[str, Any]:
        """LibraryActivityPort 的提供方：只返回统计摘要，不暴露资料内部结构。"""
        return self.store.activity_summary(owner_id)

    # ---------- 批注 ----------

    def delete_document(self, owner_id: str, document_id: str) -> dict[str, Any]:
        """删除一本教材：数据库记录、批注，以及磁盘上的页面图和插图。"""
        filename = self.store.delete_document(owner_id, document_id)
        if filename is None:
            raise document_not_found(document_id)
        safe_owner = owner_id.replace("/", "_").replace("\\", "_")
        folder = self.settings.library_root / safe_owner / filename.replace("/", "_")
        shutil.rmtree(folder, ignore_errors=True)
        return {"deleted": True, "document_id": document_id}

    def replace_extracted_content(
        self,
        owner_id: str,
        document_id: str,
        *,
        blocks: list[dict[str, Any]],
        warnings: list[str],
        page_count: int | None = None,
    ) -> dict[str, Any]:
        self.store.update_document_extraction(
            owner_id,
            document_id,
            blocks=blocks,
            warnings=warnings,
            page_count=page_count,
        )
        return self.get_document(owner_id, document_id)

    def add_annotation(
        self,
        owner_id: str,
        document_id: str,
        *,
        page: int | None,
        quote: str,
        note: str,
        style: str = "note",
        kind: str | None = None,
        block_index: int | None = None,
        start_offset: int | None = None,
        end_offset: int | None = None,
        ranges: list[dict[str, int]] | None = None,
        color: str | None = None,
        mode: str = "note",
    ) -> dict[str, Any]:
        if mode != "note":
            # explain 需要模型，必须由路由层接入模型后写入，不在这里静默降级。
            raise LibraryError(
                "invalid_annotation_mode",
                "该模式需要由路由层接入模型后再保存",
                detail={"mode": mode},
            )
        if style not in ANNOTATION_STYLES:
            raise invalid_style(style)

        resolved_color: str | None = None
        if style == "highlight":
            resolved_color = (color or DEFAULT_HIGHLIGHT_COLOR).lower()
            if resolved_color not in HIGHLIGHT_COLORS:
                raise invalid_color(color or "")

        document = self.get_document(owner_id, document_id)
        normalised_ranges: list[dict[str, Any]] = []
        if ranges:
            blocks = document.get("blocks") or []
            for range_item in ranges:
                anchor_block, anchor_start, anchor_end = self._normalise_anchor(
                    document,
                    range_item.get("block_index"),
                    range_item.get("start_offset"),
                    range_item.get("end_offset"),
                )
                if anchor_block is None:
                    continue
                text = str(blocks[anchor_block].get("text") or "")
                normalised_ranges.append(
                    {
                        "block_index": anchor_block,
                        "start_offset": anchor_start,
                        "end_offset": anchor_end,
                        "quote": text[anchor_start:anchor_end],
                    }
                )
        if not normalised_ranges:
            anchor_block, anchor_start, anchor_end = self._normalise_anchor(
                document, block_index, start_offset, end_offset
            )
            if anchor_block is not None:
                text = str((document.get("blocks") or [])[anchor_block].get("text") or "")
                normalised_ranges.append(
                    {
                        "block_index": anchor_block,
                        "start_offset": anchor_start,
                        "end_offset": anchor_end,
                        "quote": text[anchor_start:anchor_end],
                    }
                )
        note_text = (note or "").strip()
        if style == "note":
            if not note_text:
                raise annotation_empty()
            resolved_kind = kind or "note"
        else:
            # 高亮/加粗是纯标注，允许不写笔记
            resolved_kind = "mark"

        combined_quote = "\n".join(
            item["quote"] for item in normalised_ranges
        ) or quote
        return self.store.add_annotation_ranges(
            owner_id,
            document_id,
            page=page,
            quote=combined_quote,
            note=note_text,
            kind=resolved_kind,
            ranges=normalised_ranges or [
                {
                    "block_index": None,
                    "start_offset": None,
                    "end_offset": None,
                    "quote": quote,
                }
            ],
            style=style,
            color=resolved_color,
        )

    def delete_annotation(
        self, owner_id: str, document_id: str, annotation_id: str
    ) -> dict[str, Any]:
        self.get_document(owner_id, document_id)
        if not self.store.delete_annotation(owner_id, document_id, annotation_id):
            raise annotation_not_found(annotation_id)
        return {"deleted": True, "annotation_id": annotation_id}

    @staticmethod
    def _normalise_anchor(
        document: dict[str, Any],
        block_index: int | None,
        start_offset: int | None,
        end_offset: int | None,
    ) -> tuple[int | None, int | None, int | None]:
        """把前端传来的段落 + 字符区间收敛到合法范围，避免越界写坏渲染。"""
        if block_index is None:
            return None, None, None
        blocks = document.get("blocks") or []
        if not isinstance(block_index, int) or not 0 <= block_index < len(blocks):
            raise invalid_anchor("段落编号超出范围")
        text = blocks[block_index].get("text") or ""
        length = len(text)
        start = 0 if start_offset is None else int(start_offset)
        end = length if end_offset is None else int(end_offset)
        start = max(0, min(start, length))
        end = max(0, min(end, length))
        if end <= start:
            raise invalid_anchor("标注区间为空")
        return block_index, start, end

    # ---------- 检索 ----------

    def document_context(
        self,
        owner_id: str,
        document_id: str,
        query: str,
        *,
        limit: int = 5,
        window: int = 1,
    ) -> list[dict[str, Any]]:
        """按中文分词命中段落，并按"章节"把整段内容一起带上。

        只按关键词打分时，"第四条 三好学生评选条件："这种标题能命中，
        但下面的（一）（二）（三）不再重复关键词，就会被漏掉，于是回答
        "教材没写"。这里对命中段落做前后补全，并对章节标题整节展开。
        """
        document = self.get_document(owner_id, document_id)
        blocks = document.get("blocks") or []
        needle = normalize_text(query)
        terms = token_set(query)
        bigrams = _cjk_bigrams(needle) if needle else set()
        weights = _term_weights(terms, blocks)

        scored: list[tuple[float, int]] = []
        for index, block in enumerate(blocks):
            haystack = normalize_text(block.get("text") or "")
            if not haystack:
                continue
            matched = [term for term in terms if term in haystack]
            overlap = len(matched)
            # 稀有词权重更高：问"条件"时，"奖学金"这种满篇都是的词不该主导排序
            score = sum(weights.get(term, 1.0) for term in matched)
            if len(needle) >= 2 and needle in haystack:
                score += 4.0
            if score == 0 and bigrams:
                score += 0.5 * sum(1 for gram in bigrams if gram in haystack)
            if overlap:
                # 同样的命中，短段落更聚焦
                if len(haystack) <= 40:
                    score += 1.0
                    # 章节标题再加权 —— 但要短，像"4.各学院…"这种长条目不算标题
                    if HEADING_PATTERN.match(haystack):
                        score += 2.0 + (1.0 if overlap >= 2 else 0.0)
            if score > 0:
                scored.append((score, index))

        if not scored:
            return []

        best = max(score for score, _ in scored)
        # 只靠零散二元组勉强拼出来的命中不算"教材讲过"，宁可老实说没检索到
        if best < 1.0:
            return []

        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        picked = scored[:limit]
        scores: dict[int, float] = {index: score for score, index in picked}
        # 前后补全：标题/引导句后面的条目通常就在紧邻段落里
        for _, index in picked:
            for offset in range(1, window + 1):
                for neighbor in (index - offset, index + offset):
                    if 0 <= neighbor < len(blocks) and neighbor not in scores:
                        if _is_noise_line(blocks[neighbor].get("text") or ""):
                            continue
                        scores[neighbor] = 0.0
        # 命中的是"第 X 条 …"这类标题时，把这一条下面的条目一起带上
        for _, index in picked:
            text = (blocks[index].get("text") or "").strip()
            if _looks_like_clause_heading(text):
                for neighbor in range(index + 1, _clause_stop(blocks, index)):
                    scores.setdefault(neighbor, 0.0)

        # 先按相关度挑（预算不够时先丢低分的噪声段），最后按文档顺序输出
        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        chosen: list[tuple[int, float]] = []
        budget = 5000
        max_blocks = limit * 3
        for index, score in ranked:
            if len(chosen) >= max_blocks:
                break
            text = (blocks[index].get("text") or "").strip()
            if not text:
                continue
            if len(text) > budget and chosen:
                continue
            budget -= len(text)
            chosen.append((index, score))
        chosen.sort(key=lambda item: item[0])

        results: list[dict[str, Any]] = []
        for index, score in chosen:
            block = blocks[index]
            text = (block.get("text") or "").strip()
            page = block.get("page")
            citation = (
                f"{document['filename']} p.{page}"
                if page
                else f"{document['filename']} · 第 {index + 1} 段"
            )
            results.append(
                {
                    "page": page,
                    "text": text[:3000],
                    "citation": citation,
                    "score": round(score / best, 3) if best else 0.0,
                }
            )
        return results


CLAUSE_HEADING = re.compile(r"^第\s*[一二三四五六七八九十百零〇\d]+\s*[条章节部分]")
# 章节/条目标题：第X条、一、（一）、1.、（1） 等
HEADING_PATTERN = re.compile(
    r"^\s*(?:第\s*[一二三四五六七八九十百零〇\d]+\s*[条章节部分]"
    r"|[一二三四五六七八九十]+\s*[、.．]"
    r"|[（(]\s*[一二三四五六七八九十\d]+\s*[）)]"
    r"|\d+\s*[、.．])"
)


def _term_weights(terms: list[str], blocks: list[dict[str, Any]]) -> dict[str, float]:
    """按“有几个段落包含它”给词打权重：满篇都有的词降权，稀有词升权。"""
    if not terms:
        return {}
    total = max(1, len(blocks))
    counts = {term: 0 for term in terms}
    for block in blocks:
        haystack = normalize_text(block.get("text") or "")
        if not haystack:
            continue
        for term in terms:
            if term in haystack:
                counts[term] += 1
    return {
        term: 1.0 + math.log((total + 1) / (counts[term] + 1))
        for term in terms
    }


def _looks_like_clause_heading(text: str) -> bool:
    """章节标题：命中的话，下面的条目要整段带上。"""
    if not text:
        return False
    stripped = text.strip()
    if len(stripped) > 60:
        return False
    return bool(HEADING_PATTERN.match(stripped)) or stripped.endswith(("：", ":"))


def _heading_level(text: str) -> int | None:
    """给标题分级：章/节=1，第X条=2，（一）/一、=3，1.=4。不是标题返回 None。"""
    stripped = (text or "").strip()
    if not stripped or len(stripped) > 60:
        return None
    if re.match(r"^第\s*[一二三四五六七八九十百零〇\d]+\s*[章节目]", stripped):
        return 1
    if re.match(r"^第\s*[一二三四五六七八九十百零〇\d]+\s*条", stripped):
        return 2
    if re.match(r"^\s*(?:[一二三四五六七八九十]+\s*[、.．]|[（(]\s*[一二三四五六七八九十\d]+\s*[）)])", stripped):
        return 3
    if re.match(r"^\s*\d+\s*[、.．]", stripped):
        return 4
    if stripped.endswith(("：", ":")):
        return 3
    return None


def _clause_stop(blocks: list[dict[str, Any]], index: int, max_span: int = 12) -> int:
    """从标题往下，扩到下一个同级或更高级的标题为止。"""
    level = _heading_level(blocks[index].get("text") or "") or 3
    stop = index + 1
    while stop < len(blocks) and stop - index <= max_span:
        next_level = _heading_level(blocks[stop].get("text") or "")
        if next_level is not None and next_level <= level:
            break
        stop += 1
    return stop


def _is_noise_line(text: str) -> bool:
    """抬头、日期、发文号这类短行，作为"上下文"没意义，别塞进依据里。"""
    stripped = (text or "").strip()
    if not stripped or _looks_like_clause_heading(stripped):
        return False
    if len(stripped) > 16:
        return False
    return not re.search(r"[。，；！？,.;!?：:]", stripped)


def _cjk_bigrams(text: str) -> set[str]:
    """连续汉字切成二元组，作为分词之外的兜底匹配信号。"""
    grams: set[str] = set()

    def flush(run: list[str]) -> None:
        if len(run) >= 2:
            grams.update("".join(run[index : index + 2]) for index in range(len(run) - 1))

    run: list[str] = []
    for char in text:
        if "\u4e00" <= char <= "\u9fff":
            run.append(char)
        else:
            flush(run)
            run = []
    flush(run)
    return grams
