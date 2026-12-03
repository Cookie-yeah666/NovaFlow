"""题目编号、跨页续题、子题归组与空白题过滤。

这些规则不依赖路由或数据库，导入/整页视觉识别共用，便于单独测试。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.exambank.models import QuestionDraft

# 3-1 (4) / 3-1（4） / 第3题 / 1. / 1) / (4)
_SOURCE_NO = re.compile(
    r"^\s*(?P<num>"
    r"(?:\d{1,3}\s*[-－]\s*\d{1,3}(?:\s*[（(]\s*\d{1,3}\s*[)）])?)"
    r"|(?:第\s*\d{1,3}\s*题(?:\s*[（(]\s*\d{1,3}\s*[)）])?)"
    r"|(?:\d{1,3}\s*[.、．)）])"
    r"|(?:[（(]\s*\d{1,3}\s*[)）])"
    r")\s*"
)
_SUB_QUESTION = re.compile(r"^\s*(?:[a-z]\s*[)）]|[（(]\s*\d{1,2}\s*[)）])")
_CONTINUE = re.compile(r"^\s*(?:[（(]\s*续\s*[)）]|续上页|接上页|接上题)")
_TERMINAL = ("。", "！", "？", "!", "?", "；", ";", "）", ")")


def strip_source_number(text: str, source_question_no: str = "") -> tuple[str, str]:
    """把开头的原题号从题干里去掉，并返回可保存的来源题号。"""
    value = (text or "").strip()
    explicit = (source_question_no or "").strip()
    match = _SOURCE_NO.match(value)
    if match:
        number = re.sub(r"\s+", " ", match.group("num")).strip()
        return value[match.end() :].strip(), (explicit or number)
    if explicit:
        value = re.sub(rf"^\s*{re.escape(explicit)}\s*", "", value).strip()
    return value, explicit


def _looks_like_subquestion(
    draft: QuestionDraft, previous: QuestionDraft | None = None
) -> bool:
    text = (draft.question_text or "").strip()
    if not _SUB_QUESTION.match(text):
        return False
    if re.match(r"^\s*[a-z]\s*[)）]", text):
        return True
    if previous is None or previous.options:
        return False
    # (1)(2) 只有在前一题明显没写完、且本身是短子问时才并组，
    # 避免把独立的 (5) 误并进上一题。
    numbered = re.match(r"^\s*[（(]\s*\d{1,2}\s*[)）]\s*(.*)$", text, re.S)
    if numbered:
        body = numbered.group(1).strip()
        if len(body) > 40 or "？" in body or "?" in body:
            return False
    return not (previous.question_text or "").rstrip().endswith(_TERMINAL)


def _merge(previous: QuestionDraft, current: QuestionDraft) -> QuestionDraft:
    text = (current.question_text or "").strip()
    if text:
        previous.question_text = (
            (previous.question_text or "").rstrip() + "\n" + text
        ).strip()[:10000]
    if current.options:
        previous.options = [*previous.options, *current.options][:12]
    if current.reference_answer:
        previous.reference_answer = (
            (previous.reference_answer or "").rstrip()
            + ("\n" if previous.reference_answer else "")
            + current.reference_answer
        ).strip()[:10000]
    if current.analysis:
        previous.analysis = (
            (previous.analysis or "").rstrip()
            + ("\n" if previous.analysis else "")
            + current.analysis
        ).strip()[:20000]
    for field in ("knowledge_points", "error_types", "tags"):
        values = getattr(previous, field)
        for item in getattr(current, field):
            if item not in values and len(values) < 30:
                values.append(item)
    if current.source_question_no and current.source_question_no not in previous.source_question_no:
        previous.source_question_no = (
            f"{previous.source_question_no} / {current.source_question_no}".strip(" /")
        )[:80]
    if current.raw_text:
        previous.raw_text = (previous.raw_text + "\n" + current.raw_text)[:20000]
    if current.raw_options:
        previous.raw_options = [*previous.raw_options, *current.raw_options][:12]
    seen = {str(item.get("path") or "") for item in previous.media}
    for item in current.media:
        path = str(item.get("path") or "")
        if path and path not in seen and len(previous.media) < 8:
            previous.media.append(item)
            seen.add(path)
    previous.continued_on_next = current.continued_on_next
    previous.continues_previous = False
    return previous


def merge_page_continuations(
    drafts_by_page: dict[int, list[QuestionDraft]],
) -> dict[int, list[QuestionDraft]]:
    """合并跨页题：下一页第一题若声明是上一页续题，并入上一页最后一题。"""
    ordered = sorted(drafts_by_page)
    previous: QuestionDraft | None = None
    for page in ordered:
        drafts = drafts_by_page[page]
        if previous is not None and drafts:
            first = drafts[0]
            if first.continues_previous or previous.continued_on_next or _CONTINUE.match(first.question_text):
                _merge(previous, first)
                drafts = drafts[1:]
                drafts_by_page[page] = drafts
        for draft in drafts:
            if previous is not None and _looks_like_subquestion(draft, previous):
                _merge(previous, draft)
            else:
                previous = draft
    return drafts_by_page


def group_subquestions(drafts: list[QuestionDraft]) -> list[QuestionDraft]:
    """把被拆开的 a) b) 子问并回上一道题；同一大题的子问不应独立存在。"""
    grouped: list[QuestionDraft] = []
    for draft in drafts:
        if grouped and _looks_like_subquestion(draft, grouped[-1]):
            _merge(grouped[-1], draft)
        else:
            grouped.append(draft)
    return grouped


def _blank_image(path: Path) -> bool:
    try:
        from PIL import Image, ImageStat

        with Image.open(path) as image:
            gray = image.convert("L")
            if gray.width < 20 or gray.height < 12:
                return True
            stat = ImageStat.Stat(gray)
            low, high = stat.extrema[0]
            return (high - low) < 8 and stat.stddev[0] < 1.2
    except Exception:
        return False


def is_blank_question(draft: QuestionDraft) -> bool:
    """没有有效文字、且所有图都是空白图时，视为空题。"""
    text = re.sub(r"\[\[EXAM_IMG_\d{4}\]\]", "", draft.question_text or "")
    text = re.sub(r"[\s\W_]+", "", text, flags=re.UNICODE)
    if len(text) >= 4:
        return False
    if not draft.media:
        return True
    for item in draft.media:
        path = str(item.get("path") or "")
        if path and Path(path).is_file() and not _blank_image(Path(path)):
            return False
    return True


def prepare_drafts(
    drafts: list[QuestionDraft],
    *,
    source: str = "",
    source_page: str = "",
) -> list[QuestionDraft]:
    """统一去题号、补来源、合并子题、过滤空题。"""
    cleaned: list[QuestionDraft] = []
    for draft in drafts:
        question, number = strip_source_number(draft.question_text, draft.source_question_no)
        if not question.strip() and not draft.media:
            continue
        draft.question_text = question or "（空题干）"
        draft.source_question_no = number
        if source:
            draft.source = source[:200]
        if source_page:
            draft.source_page = source_page[:40]
        cleaned.append(draft)
    cleaned = group_subquestions(cleaned)
    return [draft for draft in cleaned if not is_blank_question(draft)]
