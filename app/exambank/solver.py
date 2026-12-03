"""AI 解答与自审：导出前补齐缺失答案，并让第二个模型复核。"""

from __future__ import annotations

import json
from typing import Any

from app.exambank.errors import ExamBankError
from app.exambank.latex import normalize_math_text
from app.exambank.ocr import (
    _json_payload,
    _media_data_urls,
    _reasoning_effort,
    _vision_credentials,
)

_SOLVER_PROMPT = r"""你是校园题库的解题老师。请根据题干、选项和配图，给出明确、可核对的解答。
返回严格 JSON：
{"reference_answer":"最终答案（选择题写选项+答案；证明题写结论和关键步骤）",
 "analysis":"完整解析，分步骤写，说明用到的条件、公式或图中信息",
 "knowledge_points":["知识点1","知识点2"],
 "difficulty":"简单/中等/困难",
 "confidence":0.0}

要求：
1. 必须给出答案，禁止写“待确认”“无法确定”“见图”等空话；确实条件不足时，说明缺什么条件，并给出最可能的答案。
2. 数学公式用 $...$ LaTeX，化学式用 \\ce{...}；图形题必须把图中标注、坐标、角度、单位转写后再作答。
3. 不要编造题目没有的条件；不确定的地方在解析中明确标注“假设”。
4. 只返回 JSON，不要 Markdown 代码块，不要解释 JSON 之外的内容。"""

_REVIEWER_PROMPT = r"""你是独立复核老师。请检查下面这道题的候选答案和解析是否正确。
返回严格 JSON：
{"approved":true,
 "issues":["发现的问题，没有则空数组"],
 "corrected_answer":"如果原答案有误，给出修正后的答案；否则空字符串",
 "corrected_analysis":"如果解析有误，给出修正后的解析；否则空字符串",
 "confidence":0.0}

复核标准：
1. 检查计算、符号、选项、定义域/条件、图形读数是否正确。
2. 证明题检查推理链是否完整；选择题检查选项是否唯一。
3. 答案为空、写“待确认”、与题干矛盾，必须 approved=false。
4. 不要因为写法不同就否定正确答案；只在实质性错误时修正。
5. 只返回 JSON，不要 Markdown 代码块。"""


def _clean(value: Any) -> str:
    return normalize_math_text(str(value or "").strip())[:20000]


def _append_review(analysis: str, review: dict[str, Any]) -> str:
    notes = str(review.get("review_notes") or "").strip()
    if not notes:
        return analysis
    suffix = f"\n\nAI 复核：{notes}"
    return (analysis + suffix)[:20000]


def solve_and_review(
    learning: Any,
    owner_id: str,
    question_text: str,
    options: list[str] | None = None,
    media: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """生成答案并做一次独立复核；失败抛 ExamBankError。"""
    credentials = _vision_credentials(learning, owner_id, "生成 AI 解答")
    urls = _media_data_urls(media or [])
    text = "题干：\n" + (question_text or "（未填写）")
    if options:
        text += "\n选项：\n" + "\n".join(str(item) for item in options[:12])
    content: list[dict[str, Any]] = [{"type": "text", "text": f"{text}\n\n{_SOLVER_PROMPT}"}]
    content.extend({"type": "image_url", "image_url": {"url": url}} for url in urls)
    try:
        raw = learning._chat(
            credentials,
            messages=[{"role": "user", "content": content}],
            max_tokens=16384,
            timeout_seconds=180,
            reasoning_effort=_reasoning_effort(credentials),
        )
        candidate = _json_payload(raw)
    except ExamBankError:
        raise
    except Exception as exc:
        raise ExamBankError(f"AI 解答失败：{exc}") from exc
    if not isinstance(candidate, dict):
        raise ExamBankError("AI 没有返回可用的解答")

    answer = _clean(candidate.get("reference_answer"))
    analysis = _clean(candidate.get("analysis"))
    if not answer or answer in {"待确认", "无法确定", "（未填写）"}:
        raise ExamBankError("AI 没有给出明确答案，请重试或手动补充")
    if not analysis:
        raise ExamBankError("AI 没有给出解析，无法完成导出前复核")

    review_text = (
        f"{text}\n\n候选答案：\n{answer}\n\n候选解析：\n{analysis}\n\n{_REVIEWER_PROMPT}"
    )
    review_content: list[dict[str, Any]] = [{"type": "text", "text": review_text}]
    review_content.extend({"type": "image_url", "image_url": {"url": url}} for url in urls)
    try:
        review_raw = learning._chat(
            credentials,
            messages=[{"role": "user", "content": review_content}],
            max_tokens=8192,
            timeout_seconds=120,
            reasoning_effort=_reasoning_effort(credentials),
        )
        review = _json_payload(review_raw)
    except Exception as exc:
        raise ExamBankError(f"AI 复核失败：{exc}") from exc
    if not isinstance(review, dict):
        raise ExamBankError("AI 复核没有返回可用结果")

    approved = bool(review.get("approved"))
    corrected_answer = _clean(review.get("corrected_answer"))
    corrected_analysis = _clean(review.get("corrected_analysis"))
    issues = review.get("issues") or []
    if not isinstance(issues, list):
        issues = [str(issues)]
    if not approved and corrected_answer:
        answer = corrected_answer
    if not approved and corrected_analysis:
        analysis = corrected_analysis
    if not approved and not corrected_answer and not corrected_analysis:
        raise ExamBankError("AI 复核未通过，且没有给出修正答案；已中止导出，请人工校对后重试")
    if not approved and not analysis:
        raise ExamBankError("AI 复核修正后没有解析；已中止导出，请人工校对后重试")
    if approved:
        notes = "已通过独立复核。"
    else:
        notes = "复核发现问题并已修正：" + "；".join(str(item)[:200] for item in issues[:4])
    analysis = _append_review(analysis, {"review_notes": notes})

    return {
        "reference_answer": answer[:10000],
        "analysis": analysis[:20000],
        "knowledge_points": candidate.get("knowledge_points") or [],
        "difficulty": str(candidate.get("difficulty") or "").strip(),
        "reviewed": True,
        "review_notes": notes,
        "confidence": candidate.get("confidence", 0.0),
    }
