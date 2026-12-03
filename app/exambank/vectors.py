"""无外部依赖的轻量文本向量。

题库匹配需要“语义相近”信号，但当前部署不引入 embedding 服务。
这里用字符 n-gram + 词哈希做稳定的 256 维向量；结果可复现，足以
作为规则分数的补充，后续可无缝替换为真正的向量列。
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any

DIMS = 256
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")


def _tokens(text: str) -> list[str]:
    value = (text or "").lower()
    words = _TOKEN_RE.findall(value)
    result = list(words)
    result.extend(f"{words[i]}{words[i + 1]}" for i in range(len(words) - 1))
    return result


def hashed_embedding(text: str, dims: int = DIMS) -> list[float]:
    """稳定哈希向量；同样输入在任何进程都得到同样结果。"""
    if dims <= 0:
        return []
    vector = [0.0] * dims
    for token in _tokens(text):
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "big") % dims
        sign = 1.0 if digest[4] & 1 else -1.0
        vector[index] += sign
    norm = math.sqrt(sum(value * value for value in vector))
    if norm:
        vector = [value / norm for value in vector]
    return vector


def cosine(left: list[float], right: list[float]) -> float:
    if not left or not right:
        return 0.0
    size = min(len(left), len(right))
    dot = sum(left[index] * right[index] for index in range(size))
    return max(0.0, min(1.0, dot))


def question_text(question: dict[str, Any]) -> str:
    options = question.get("options") or []
    parts = [
        str(question.get("question_text") or ""),
        " ".join(str(option) for option in options),
        " ".join(str(item) for item in (question.get("knowledge_points") or [])),
        " ".join(str(item) for item in (question.get("error_types") or [])),
    ]
    return "\n".join(part for part in parts if part)


def question_embedding(question: dict[str, Any]) -> list[float]:
    return hashed_embedding(question_text(question))
