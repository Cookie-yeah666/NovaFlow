"""把 AI 的图片角色判断写回题干和 media。

原则：
- ``stem_inline``：图片是题干缺失的一部分（公式截图、符号、短文本），
  原位替换成 LaTeX/文本，并从附图里移除；
- ``auxiliary_figure``：几何图、函数图、架构图等，题干去掉图仍成立，
  从题干移除 token，保留在 media 里放题干下方；
- 无法判断时保留为附图，至少不丢信息。
"""

from __future__ import annotations

import re
from typing import Any

from app.exambank.models import QuestionDraft

_IMAGE_TOKEN = re.compile(r"\[\[EXAM_IMG_\d{4}\]\]")
_ROLE_ALIASES = {
    "stem": "stem_inline",
    "stem_inline": "stem_inline",
    "inline": "stem_inline",
    "question": "stem_inline",
    "题干": "stem_inline",
    "题干信息": "stem_inline",
    "题干内": "stem_inline",
    "auxiliary": "auxiliary_figure",
    "auxiliary_figure": "auxiliary_figure",
    "figure": "auxiliary_figure",
    "diagram": "auxiliary_figure",
    "附图": "auxiliary_figure",
    "辅助": "auxiliary_figure",
    "辅助信息": "auxiliary_figure",
    "架构图": "auxiliary_figure",
    "几何图": "auxiliary_figure",
    "unreadable": "unreadable",
    "unknown": "unreadable",
}


def _normalize_role(value: Any) -> str:
    text = str(value or "").strip().lower()
    return _ROLE_ALIASES.get(text, "unreadable")


def _normalize_latex(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("$$") and text.endswith("$$") and len(text) >= 4:
        text = text[2:-2]
    elif text.startswith("$") and text.endswith("$") and len(text) >= 2:
        text = text[1:-1]
    return text.strip()


def _inline_replacement(item: dict[str, Any]) -> str:
    latex = _normalize_latex(item.get("latex"))
    if latex:
        return f" ${latex}$ "
    text = str(item.get("text") or "").strip()
    if text:
        return f" {text} "
    return " "


def _clean(text: str) -> str:
    text = _IMAGE_TOKEN.sub("", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def apply_media_classification(
    draft: QuestionDraft,
    classifications: list[dict[str, Any]],
) -> QuestionDraft:
    """按分类改写题干/选项；不修改原始图片文件。"""
    raw_question = draft.raw_text or _clean(draft.question_text)
    raw_options = list(draft.raw_options or draft.options)
    by_index: dict[int, dict[str, Any]] = {}
    for item in classifications:
        if not isinstance(item, dict):
            continue
        try:
            index = int(item.get("index"))
        except (TypeError, ValueError):
            continue
        by_index[index] = item

    remaining: list[dict[str, Any]] = []
    for index, media in enumerate(draft.media):
        if not isinstance(media, dict):
            continue
        token = str(media.get("token") or "").strip()
        result = by_index.get(index) or {}
        role = _normalize_role(result.get("role"))
        if token and role == "stem_inline":
            replacement = _inline_replacement(result)
            raw_question = raw_question.replace(token, replacement)
            raw_options = [option.replace(token, replacement) for option in raw_options]
            continue
        if token:
            raw_question = raw_question.replace(token, "")
            raw_options = [option.replace(token, "") for option in raw_options]
        kept = {key: value for key, value in media.items() if key != "token"}
        if role == "auxiliary_figure":
            kept["role"] = "figure"
            for key in ("caption", "description"):
                value = str(result.get(key) or "").strip()
                if value:
                    kept[key] = value[:500]
        elif role == "unreadable":
            kept["role"] = "figure"
            kept["caption"] = str(result.get("caption") or "未识别图片")[:500]
        else:
            kept["role"] = "figure"
        remaining.append(kept)

    question_text = _clean(raw_question)[:10000]
    options = [_clean(option) for option in raw_options if _clean(option)][:12]
    if not question_text:
        question_text = "（图片题，请结合附图识别或人工补录题干）"
    return draft.model_copy(
        update={
            "question_text": question_text,
            "raw_text": _clean(raw_question)[:20000],
            "raw_options": raw_options[:12],
            "options": options,
            "media": remaining[:8],
        }
    )
