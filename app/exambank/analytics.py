"""学情聚合（C17–C21）。

输入是题库题目字典和作答事件；所有口径集中在这里，路由只做读写。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any


def mastery_label(sample_size: int, correct_rate: float) -> str:
    if sample_size < 3:
        return "insufficient_data"
    if correct_rate < 0.4:
        return "not_mastered"
    if correct_rate < 0.75:
        return "learning"
    return "mastered"


def _question_map(questions: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(item.get("id")): item for item in questions if item.get("id")}


def compute_mastery(
    questions: list[dict[str, Any]], events: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    by_question = _question_map(questions)
    buckets: dict[str, list[int]] = defaultdict(list)
    for event in events:
        question = by_question.get(str(event.get("question_id")))
        if not question:
            continue
        points = question.get("knowledge_points") or ["未分类"]
        if isinstance(points, str):
            points = [points]
        correct = 1 if event.get("is_correct") else 0
        for point in points:
            name = str(point).strip() or "未分类"
            buckets[name].append(correct)
    result: list[dict[str, Any]] = []
    for name, values in buckets.items():
        rate = sum(values) / len(values)
        result.append(
            {
                "knowledge_point": name,
                "sample_size": len(values),
                "correct_rate": round(rate, 4),
                "mastery": mastery_label(len(values), rate),
            }
        )
    result.sort(key=lambda item: (item["correct_rate"], -item["sample_size"], item["knowledge_point"]))
    return result


def summarize_attempts(
    questions: list[dict[str, Any]], events: list[dict[str, Any]]
) -> dict[str, Any]:
    by_question = _question_map(questions)
    total = len(events)
    correct = sum(1 for item in events if item.get("is_correct"))
    mastery = compute_mastery(questions, events)
    weak = [item for item in mastery if item["mastery"] in {"not_mastered", "learning"}]
    error_counts: Counter[str] = Counter()
    for event in events:
        if event.get("is_correct"):
            continue
        label = str(event.get("error_type") or "").strip()
        if not label:
            question = by_question.get(str(event.get("question_id"))) or {}
            error_types = question.get("error_types") or []
            label = str(error_types[0]).strip() if error_types else "未标注"
        error_counts[label] += 1
    return {
        "total_attempts": total,
        "correct_attempts": correct,
        "accuracy": round(correct / total, 4) if total else 0.0,
        "mastered_count": sum(1 for item in mastery if item["mastery"] == "mastered"),
        "weak_count": sum(1 for item in mastery if item["mastery"] == "not_mastered"),
        "weak_points": weak[:8],
        "error_distribution": [
            {"error_type": name, "count": count}
            for name, count in error_counts.most_common()
        ],
        "last_activity": events[0]["created_at"] if events else "",
        "algorithm_version": "v1",
    }
