"""题目匹配与相似题（C15/C16/C22）。

匹配分由知识点、易错点、难度、题干 Jaccard 和轻量哈希向量组成；
向量只用于补充语义相近信号，不依赖外部 embedding 服务。
"""

from __future__ import annotations

import re
from typing import Any

from app.exambank.vectors import cosine, question_embedding

try:  # 中文分词优先；缺依赖时退化为字符片段
    import jieba
except ImportError:  # pragma: no cover - optional dependency
    jieba = None


_STOP = {
    "的", "了", "是", "在", "和", "与", "及", "或", "一个", "下列", "关于",
    "什么", "哪一项", "正确", "错误", "请", "求", "计算", "已知", "若",
}


def _terms(text: str) -> set[str]:
    text = str(text or "").strip().lower()
    if not text:
        return set()
    if jieba is not None:
        words = [item.strip() for item in jieba.lcut(text)]
    else:  # pragma: no cover - exercised only without jieba
        words = re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", text)
    return {item for item in words if item and item not in _STOP and not re.fullmatch(r"[\W_]+", item)}


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _tags(question: dict[str, Any], key: str) -> set[str]:
    value = question.get(key) or []
    if isinstance(value, str):
        value = [value]
    return {str(item).strip().lower() for item in value if str(item).strip()}


def _difficulty_score(left: str, right: str) -> float:
    order = {"easy": 0.0, "medium": 0.5, "hard": 1.0}
    a = order.get(str(left), 0.5)
    b = order.get(str(right), 0.5)
    return 1.0 - abs(a - b)


def score_pair(question: dict[str, Any], candidate: dict[str, Any]) -> tuple[float, list[str]]:
    if question.get("fingerprint") and question.get("fingerprint") == candidate.get("fingerprint"):
        return 1.0, ["题干与选项完全相同"]

    reasons: list[str] = []
    kp_left, kp_right = _tags(question, "knowledge_points"), _tags(candidate, "knowledge_points")
    error_left, error_right = _tags(question, "error_types"), _tags(candidate, "error_types")
    kp_score = _jaccard(kp_left, kp_right)
    error_score = _jaccard(error_left, error_right)
    difficulty_score = _difficulty_score(question.get("difficulty", ""), candidate.get("difficulty", ""))
    text_score = _jaccard(
        _terms(question.get("question_text", "")),
        _terms(candidate.get("question_text", "")),
    )
    left_vector = question.get("embedding") or question_embedding(question)
    right_vector = candidate.get("embedding") or question_embedding(candidate)
    vector_score = cosine(left_vector, right_vector)
    score = (
        0.35 * kp_score
        + 0.10 * error_score
        + 0.15 * difficulty_score
        + 0.15 * text_score
        + 0.25 * vector_score
    )

    if kp_score:
        reasons.append("知识点重合：" + "、".join(sorted(kp_left & kp_right)[:4]))
    if error_score:
        reasons.append("易错点相近：" + "、".join(sorted(error_left & error_right)[:4]))
    if difficulty_score >= 0.999:
        reasons.append("难度相同：" + {"easy": "易", "medium": "中", "hard": "难"}.get(
            str(question.get("difficulty")), str(question.get("difficulty"))
        ))
    if text_score >= 0.18:
        reasons.append("题干表述相近")
    if vector_score >= 0.2:
        reasons.append(f"语义相近（{round(vector_score * 100)}%）")
    return round(min(score, 1.0), 4), reasons


def rank_candidates(
    question: dict[str, Any],
    candidates: list[dict[str, Any]],
    *,
    limit: int = 5,
    exclude_same_kind: bool = True,
) -> list[dict[str, Any]]:
    scored: list[dict[str, Any]] = []
    for candidate in candidates:
        if candidate.get("id") == question.get("id"):
            continue
        if exclude_same_kind and candidate.get("kind") == question.get("kind"):
            continue
        score, reasons = score_pair(question, candidate)
        if score < 0.12:
            continue
        scored.append({**candidate, "score": score, "reasons": reasons})
    scored.sort(key=lambda item: (item["score"], item.get("created_at", "")), reverse=True)
    return scored[: max(1, min(limit, 20))]
