"""错题图片识别：复用学习空间已经配置好的视觉模型。"""

from __future__ import annotations

import base64
import json
import re
from typing import Any

from app.exambank.errors import ExamBankError
from app.exambank.latex import normalize_math_text
from app.exambank.grouping import strip_source_number
from app.exambank.models import QuestionDraft

_DIFFICULTY = {"简单": "easy", "容易": "easy", "中等": "medium", "一般": "medium", "困难": "hard", "难": "hard"}

_MULTI_PROMPT = """你是校园错题库的版面理解助手。请分析这张图片，把其中所有题目按版面逐题切分，返回严格 JSON。
格式：
{"questions":[{
  "question_text":"完整题干，保留必要的换行",
  "options":["A. ...","B. ..."],
  "reference_answer":"参考答案；不确定时写“待确认”",
  "analysis":"逐步解析；没有把握时写简要思路",
  "knowledge_points":["知识点1","知识点2"],
  "difficulty":"简单/中等/困难",
  "source_question_no":"原题号，例如 3-1 (4)；没有则空字符串",
  "continues_previous":false,
  "continued_on_next":false,
  "question_bbox":[x1,y1,x2,y2],
  "figures":[{"bbox":[x1,y1,x2,y2],"caption":"图1 简要说明"}]
}]}

要求：
1. 按从上到下、从左到右的顺序输出，不能漏题；题号、分值、材料说明都属于对应题目。
2. 同一道大题下的 (1)(2)(3) 小问不要拆成多道题，保留在同一个 question_text 中；只有彼此独立的题才拆开。
3. 题干中的数学公式用 $...$ LaTeX，化学式用 \\ce{...}；保留上下标、矩阵、几何符号、单位，不要输出乱码。
4. 带图题：question_bbox 要包住题干和图形；figures 里单独标出每个图形区域，caption 写“图1/图2”或图中关键信息。没有图形则为空数组。
5. 尽量给出参考答案和解析；题干、选项、图形中的文字都要转写，不能只写“见图”。
6. 坐标是原图归一化坐标（0-1），左上为 (0,0)；无法定位时 question_bbox 用 null。
7. 不要题干开头保留题号（如 3-1 (4)），把题号放进 source_question_no；题干从题意本身开始。
8. 如果本页第一题是上一页题目的延续（句子上半截不完整、从选项/小问中间开始），continues_previous=true；如果本页最后一题明显延续到下一页，continued_on_next=true。没有则 false。
9. 同一大题的共享题干和 a) b) c) 或 (1)(2) 小问必须合成一道题；子问不能脱离题干单独返回。宁可保守合并，不要拆散。
10. 空白题、空白图、只有题号没有内容的块不要返回。
11. 只返回 JSON，不要 Markdown 代码块，不要解释。"""


def _clean_inline_latex(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("$$") and text.endswith("$$") and len(text) >= 4:
        text = text[2:-2]
    elif text.startswith("$") and text.endswith("$") and len(text) >= 2:
        text = text[1:-1]
    return text.strip()


def _vision_credentials(learning: Any, owner_id: str, action: str = "导入图片") -> dict[str, Any]:
    """返回视觉模型配置。

    DeepSeek Flash 已支持图片输入，因此不能按模型名判断是否具备视觉能力；
    这里只确认用户确实配置了模型。真正的图片能力由模型接口返回决定。
    """
    credentials = learning.credentials(owner_id)
    if not credentials:
        raise ExamBankError(
            "当前账号还没有配置视觉模型。请到「学习空间 → 模型设置」"
            "新增模型并测试连接后再"
            f"{action}。"
        )
    return credentials


def _reasoning_effort(credentials: dict[str, Any]) -> str | None:
    """DeepSeek 视觉默认先思考，思考 token 会吃光 max_tokens。

    整页识别只需要按版面转写，不需要长推理；对 DeepSeek 关闭思考，
    速度更快，也不会出现 finish_reason=length、content 为空。
    其他 provider 不传这个字段，避免不兼容。
    """

    base = str(credentials.get("base_url") or "").lower()
    model = str(credentials.get("model") or "").lower()
    if "deepseek" in base or model.startswith("deepseek"):
        return "none"
    return None


_FORMAT_PROMPT = r"""你是数学题库的排版修复助手。只修复题干和答案中的 LaTeX 写法，绝对不要改写、增删题目内容、数字、选项或答案含义。
规则：
1. 数学公式用 $...$ 包裹；多行公式可用 $$...$$。
2. 使用标准 LaTeX 命令：\langle、\rangle、\varnothing、\subseteq、\subseteq、\mid、\text{...}、\frac{...}{...}、\{、\}。
3. 修复缺少反斜杠的常见命令，例如 langle/rangle/varnothing/subseteq/mid；但不确定时保留原文。
4. 保留原有换行、题号、选项和中文说明；不要把所有文字塞进公式。
5. 答案只修公式和转义，不改变答案含义，不添加原答案没有的步骤；纯文字答案原样保留。
6. 必须输出完整命令，禁止输出 `\{langle`、`\{rangle` 这种半转义写法；花括号用 `\{`/`\}`，角括号用 `\langle`/`\rangle`，空集用 `\varnothing`。
7. 输入可能是页面上的可读符号（⊕、⊗、∪、∩、⟨、⟩、∅、⊆、∈、×、→），请还原成对应 LaTeX 命令；不要把 ⊕ 原样留在输出里。
8. 只返回 JSON：{"question_text":"...","reference_answer":"..."}；不要 Markdown 代码块，不要解释。"""


_MALFORMED_TEX = re.compile(
    r"\\\{(langle|rangle|ldots|cdots|forall|exists|subseteq|subset|in|notin|cup|cap|emptyset|varnothing|mathbb|text|left|right)"
)


def _repair_tex_escapes(text: str) -> str:
    """修模型常见的 \\{langle 半转义；只动已知命令，不碰普通花括号。"""
    return _MALFORMED_TEX.sub(r"\\\1", text or "")


def format_question_text(
    learning: Any,
    owner_id: str,
    question_text: str,
    reference_answer: str = "",
) -> dict[str, str]:
    """让模型只做 LaTeX/转义修复，不改变题意。"""
    credentials = _vision_credentials(learning, owner_id, "重排题干")
    user = json.dumps(
        {
            "question_text": question_text or "",
            "reference_answer": reference_answer or "",
        },
        ensure_ascii=False,
    )
    try:
        raw = learning._chat(
            credentials,
            messages=[
                {"role": "system", "content": _FORMAT_PROMPT},
                {"role": "user", "content": user},
            ],
            max_tokens=8192,
            timeout_seconds=120,
        )
        payload = _json_payload(raw)
    except ExamBankError:
        raise
    except ValueError as exc:
        raise ExamBankError(f"AI 重排失败：{exc}") from exc
    except Exception as exc:
        raise ExamBankError(f"AI 重排失败：{exc}") from exc
    if not isinstance(payload, dict):
        raise ExamBankError("AI 没有返回可用的排版结果")
    result_question = str(payload.get("question_text") or "").strip()
    result_answer = str(payload.get("reference_answer") or "").strip()
    if not result_question:
        raise ExamBankError("AI 没有返回题干，请重试或手动修改")
    return {
        "question_text": normalize_math_text(_repair_tex_escapes(result_question))[:10000],
        "reference_answer": normalize_math_text(_repair_tex_escapes(result_answer))[:10000],
    }


def _normalize_difficulty(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text in {"easy", "medium", "hard"}:
        return text
    return _DIFFICULTY.get(text, "medium")


def _json_payload(content: str) -> Any:
    value = (content or "").strip()
    # 兼容模型在 JSON 前后加一句“以下是结果”或 Markdown 代码围栏。
    start = min([index for index in (value.find("{"), value.find("[")) if index >= 0], default=-1)
    if start < 0:
        raise ValueError("模型没有返回 JSON")
    try:
        payload, _ = json.JSONDecoder().raw_decode(value[start:])
    except json.JSONDecodeError as exc:
        raise ValueError(f"模型返回的 JSON 不完整：{exc}") from exc
    return payload


def _as_text_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value or "").strip()
    if not text:
        return []
    return [part.strip() for part in re.split(r"[,，、;；\n]+", text) if part.strip()]


def _media_for_question(learning: Any, image_path: Any, index: int, payload: dict[str, Any]) -> list[dict[str, Any]]:
    media: list[dict[str, Any]] = []
    question_path = str(image_path)
    bbox = payload.get("question_bbox")
    if bbox:
        try:
            cropped = learning._crop_question(
                image_path, bbox, suffix=f"q{index}", padding=0.025, bottom_padding=0.06
            )
            if cropped:
                question_path = str(cropped)
        except Exception:
            pass
    media.append({"kind": "image", "path": question_path, "role": "question"})
    if str(question_path) != str(image_path) and len(media) < 8:
        media.append({"kind": "image", "path": str(image_path), "role": "page", "caption": "原页对照"})

    figures = payload.get("figures")
    if isinstance(figures, list):
        for figure_index, figure in enumerate(figures, start=1):
            if len(media) >= 8:
                break
            if not isinstance(figure, dict):
                continue
            figure_bbox = figure.get("bbox")
            if not figure_bbox:
                continue
            try:
                cropped = learning._crop_question(
                    image_path,
                    figure_bbox,
                    suffix=f"q{index}-fig{figure_index}",
                    padding=0.04,
                    bottom_padding=0.10,
                )
            except Exception:
                cropped = None
            if cropped:
                media.append(
                    {
                        "kind": "image",
                        "path": str(cropped),
                        "role": "figure",
                        "caption": str(figure.get("caption") or "")[:120],
                    }
                )
    return media


def _draft_from_payload(learning: Any, image_path: Any, index: int, payload: dict[str, Any]) -> QuestionDraft | None:
    question_text = str(payload.get("question_text") or "").strip()
    if not question_text:
        return None
    question_text, source_no = strip_source_number(question_text, str(payload.get("source_question_no") or ""))
    question_text = normalize_math_text(question_text)
    options = payload.get("options")
    if not isinstance(options, list):
        options = []
    return QuestionDraft(
        question_text=question_text[:10000],
        source_question_no=source_no[:80],
        continues_previous=bool(payload.get("continues_previous")),
        continued_on_next=bool(payload.get("continued_on_next")),
        options=[
            normalize_math_text(str(option).strip())
            for option in options
            if str(option).strip()
        ][:12],
        reference_answer=normalize_math_text(
            str(payload.get("reference_answer") or "").strip()
        )[:10000],
        analysis=normalize_math_text(
            str(payload.get("analysis") or "").strip()
        )[:20000],
        knowledge_points=_as_text_list(payload.get("knowledge_points"))[:30],
        difficulty=_normalize_difficulty(payload.get("difficulty")),
        source="图片 AI 切题",
        media=_media_for_question(learning, image_path, index, payload),
    )


def extract_image_questions(
    learning: Any,
    owner_id: str,
    image_base64: str,
    *,
    max_tokens: int = 32768,
    timeout_seconds: int = 120,
) -> list[QuestionDraft]:
    """把一张整页图片按 AI 版面理解切成多道可校对草稿。

    与 ``extract_image_question`` 使用同一视觉模型配置；模型无法返回
    多题结构时回退到旧单题提取，避免图片导入整体不可用。
    """
    credentials = _vision_credentials(learning, owner_id, "导入图片")

    try:
        image_path, image_data = learning.preprocess_image(image_base64, owner_id)
        encoded = base64.b64encode(image_data).decode("ascii")
        content = learning._chat(
            credentials,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": _MULTI_PROMPT},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
                        },
                    ],
                }
            ],
            # 整页可能有十几道题；关闭思考后仍给足正文额度，避免
            # 第 4~6 页这种题量大的页面被截断。额度可由页面设置覆盖。
            max_tokens=max(2048, min(65536, int(max_tokens))),
            timeout_seconds=max(30, min(600, int(timeout_seconds))),
            reasoning_effort=_reasoning_effort(credentials),
        )
        payload = _json_payload(content)
    except ExamBankError:
        raise
    except ValueError as exc:
        raise ExamBankError(str(exc)) from exc
    except Exception as exc:  # 网络/模型/JSON 错误统一成可展示文案
        raise ExamBankError(f"图片识别失败：{exc}") from exc

    raw_questions = payload.get("questions") if isinstance(payload, dict) else payload
    if not isinstance(raw_questions, list):
        raw_questions = []
    drafts: list[QuestionDraft] = []
    for index, item in enumerate(raw_questions, start=1):
        if isinstance(item, dict):
            draft = _draft_from_payload(learning, image_path, index, item)
            if draft is not None:
                drafts.append(draft)
        if len(drafts) >= 20:
            break

    if drafts:
        return drafts

    # 模型没有按多题 JSON 返回时，退回原来的单题提取。
    try:
        single = extract_image_question(learning, owner_id, image_base64)
    except ExamBankError:
        raise
    return [single]


def extract_image_question(learning: Any, owner_id: str, image_base64: str) -> QuestionDraft:
    """兼容旧调用：只取图片中的第一题。"""
    credentials = _vision_credentials(learning, owner_id, "导入图片")

    try:
        image_path, image_data = learning.preprocess_image(image_base64, owner_id)
        extracted = learning._http_extraction(image_data, "", credentials, max_tokens=4096, timeout_seconds=120)
    except ExamBankError:
        raise
    except ValueError as exc:
        raise ExamBankError(str(exc)) from exc
    except Exception as exc:  # 网络/模型错误统一成可展示文案
        raise ExamBankError(f"图片识别失败：{exc}") from exc

    if not isinstance(extracted, dict) or not str(extracted.get("question_text") or "").strip():
        raise ExamBankError("图片里没有识别出题干，请换一张更清晰的图片。")

    media_path = str(image_path)
    bbox = extracted.get("question_bbox")
    if bbox:
        try:
            cropped = learning._crop_question(image_path, bbox, padding=0.025, bottom_padding=0.06)
            if cropped:
                media_path = str(cropped)
        except Exception:
            pass

    return QuestionDraft(
        question_text=normalize_math_text(
            str(extracted.get("question_text") or "").strip()
        ),
        options=[
            normalize_math_text(str(option))
            for option in (extracted.get("options") or [])
        ],
        reference_answer=normalize_math_text(
            str(extracted.get("reference_answer") or "")
        ),
        analysis=normalize_math_text(str(extracted.get("analysis") or "")),
        knowledge_points=[str(item) for item in (extracted.get("knowledge_points") or [])],
        difficulty=_normalize_difficulty(extracted.get("difficulty")),
        source="图片 OCR",
        media=[{"kind": "image", "path": media_path, "role": "question"}],
    )


_CLASSIFY_PROMPT = """你是校园错题库的图片角色分类器。题干里可能嵌入多张图片，必须逐张判断它在题目中的作用。
角色只有三种：
- stem_inline：这张图是题干文字的一部分，例如老师直接截图的公式、数学符号、短句、表格片段。去掉它，题干会缺条件、缺公式或不成立。必须尽量给出 LaTeX（数学/化学）或文字转写。
- auxiliary_figure：几何图、函数图、流程图、408 架构图、示意图、统计图表等。去掉它，题干仍然完整，图只是辅助理解或限制题目唯一性。给出 caption 和 description，不要塞回题干。
- unreadable：图片太糊或无法判断；保留为附图。

请返回严格 JSON：
{"images":[{"index":1,"role":"stem_inline","latex":"x^2+1","text":"","caption":"","description":"","confidence":0.95}]}

要求：
1. index 是题干中 [图1]、[图2] 的编号，从 1 开始；每张图都要返回，不能漏。
2. 公式截图、数学符号、短文本一律优先 stem_inline，不要因为它们长得像图片就归为 auxiliary_figure。
3. 几何图、函数图、架构图、流程图、表格图一律 auxiliary_figure；给出 caption（如图1 三角形ABC）和 description（图中关键标注/连线/坐标）。
4. stem_inline 的 latex 不要带 $ 符号；非数学文本放 text；没有把握时 role 用 unreadable。
5. 只返回 JSON，不要 Markdown 代码块，不要解释。"""

_ANALYZE_PROMPT = """你是校园错题库的阅卷助手。下面给出题干、选项，以及题干相关的配图（可能是几何图、函数图、表格、化学式或手写符号）。
请结合文字和图片，返回严格 JSON：
{"reference_answer":"参考答案；不确定时写“待确认”",
 "analysis":"逐步解析，说明用到了图中哪些条件",
 "knowledge_points":["知识点1","知识点2"],
 "difficulty":"简单/中等/困难",
 "figure_notes":"图中关键标注/公式的转写，便于学生核对"}

要求：
1. 图形题必须把图中标注、坐标、角度、单位、符号转写出来，再据此作答；不能只写“由图可知”。
2. 数学公式用 $...$ LaTeX，化学式用 \\ce{...}；保留上下标、矩阵、几何符号。
3. 若图片只是装饰或与题干无关，在 figure_notes 说明，不要编造条件。
4. 不要输出 Markdown，不要解释，只返回 JSON。"""


def _media_data_urls(media: list[dict[str, Any]], limit: int = 8) -> list[str]:
    from pathlib import Path

    urls: list[str] = []
    for item in media:
        if not isinstance(item, dict) or str(item.get("role") or "") == "page":
            continue
        raw = str(item.get("path") or "").strip()
        if not raw:
            continue
        path = Path(raw)
        if not path.is_file():
            continue
        suffix = path.suffix.lower().lstrip(".") or "png"
        if suffix == "jpeg":
            suffix = "jpg"
        if suffix not in {"png", "jpg", "webp", "gif"}:
            continue
        try:
            payload = base64.b64encode(path.read_bytes()).decode("ascii")
        except OSError:
            continue
        urls.append(f"data:image/{suffix};base64,{payload}")
        if len(urls) >= limit:
            break
    return urls


def analyze_question_images(
    learning: Any,
    owner_id: str,
    question_text: str,
    options: list[str],
    media: list[dict[str, Any]],
) -> dict[str, Any]:
    """让视觉模型结合题干和配图给出参考答案/解析。"""
    credentials = _vision_credentials(learning, owner_id, "让 AI 分析图片")
    urls = _media_data_urls(media)
    if not urls:
        raise ExamBankError("这道题没有可读取的配图，无法做图片分析。")
    text = "题干：\n" + (question_text or "（未填写）")
    if options:
        text += "\n选项：\n" + "\n".join(options[:12])
    content: list[dict[str, Any]] = [{"type": "text", "text": f"{text}\n\n{_ANALYZE_PROMPT}"}]
    content.extend({"type": "image_url", "image_url": {"url": url}} for url in urls)
    try:
        raw = learning._chat(
            credentials,
            messages=[{"role": "user", "content": content}],
            max_tokens=8192,
            timeout_seconds=120,
        )
        payload = _json_payload(raw)
    except ExamBankError:
        raise
    except ValueError as exc:
        raise ExamBankError(str(exc)) from exc
    except Exception as exc:
        raise ExamBankError(f"图片分析失败：{exc}") from exc
    if not isinstance(payload, dict):
        raise ExamBankError("模型没有返回题目分析结果")
    return {
        "reference_answer": str(payload.get("reference_answer") or "").strip()[:10000],
        "analysis": str(payload.get("analysis") or "").strip()[:20000],
        "knowledge_points": _as_text_list(payload.get("knowledge_points"))[:30],
        "difficulty": _normalize_difficulty(payload.get("difficulty")),
        "figure_notes": str(payload.get("figure_notes") or "").strip()[:4000],
    }


def classify_question_media(
    learning: Any,
    owner_id: str,
    question_text: str,
    options: list[str],
    media: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """让视觉模型判断每张图是题干公式还是辅助图。

    返回的 ``index`` 是 ``media`` 的下标，调用方据此原位替换/保留。
    """
    from pathlib import Path

    credentials = _vision_credentials(learning, owner_id, "分析图片")
    valid: list[tuple[int, str, str]] = []
    for index, item in enumerate(media):
        if not isinstance(item, dict) or str(item.get("role") or "") == "page":
            continue
        raw = str(item.get("path") or "").strip()
        if not raw:
            continue
        path = Path(raw)
        if not path.is_file():
            continue
        suffix = path.suffix.lower().lstrip(".") or "png"
        if suffix == "jpeg":
            suffix = "jpg"
        if suffix not in {"png", "jpg", "webp", "gif"}:
            continue
        try:
            payload = base64.b64encode(path.read_bytes()).decode("ascii")
        except OSError:
            continue
        token = str(item.get("token") or "").strip()
        valid.append((index, token, f"data:image/{suffix};base64,{payload}"))
        if len(valid) >= 8:
            break
    if not valid:
        raise ExamBankError("这道题没有可读取的图片文件，无法做图片角色分析。")

    labels: dict[str, str] = {}
    for number, (_, token, _) in enumerate(valid, start=1):
        if token:
            labels[token] = f"[图{number}]"
    shown = str(question_text or "")
    for token, label in labels.items():
        shown = shown.replace(token, label)
    shown_options = [str(option) for option in options[:12]]
    for index, option in enumerate(shown_options):
        for token, label in labels.items():
            shown_options[index] = shown_options[index].replace(token, label)

    prompt = f"题干：\n{shown or '（未填写）'}"
    if shown_options:
        prompt += "\n选项：\n" + "\n".join(shown_options)
    prompt += f"\n\n图1 到 图{len(valid)} 分别对应下面上传的图片。\n{_CLASSIFY_PROMPT}"
    content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    content.extend(
        {"type": "image_url", "image_url": {"url": url}} for _, _, url in valid
    )
    try:
        raw = learning._chat(
            credentials,
            messages=[{"role": "user", "content": content}],
            max_tokens=8192,
            timeout_seconds=120,
        )
        payload = _json_payload(raw)
    except ExamBankError:
        raise
    except ValueError as exc:
        raise ExamBankError(str(exc)) from exc
    except Exception as exc:
        raise ExamBankError(f"图片角色分析失败：{exc}") from exc

    raw_items = payload.get("images") if isinstance(payload, dict) else payload
    if not isinstance(raw_items, list):
        raw_items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(raw_items, list):
        raw_items = []
    by_number: dict[int, dict[str, Any]] = {}
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        try:
            number = int(item.get("index"))
        except (TypeError, ValueError):
            continue
        if 1 <= number <= len(valid):
            by_number[number] = item

    results: list[dict[str, Any]] = []
    for number, (media_index, token, _) in enumerate(valid, start=1):
        item = by_number.get(number) or {}
        role = str(item.get("role") or "").strip().lower()
        if role not in {"stem_inline", "auxiliary_figure", "unreadable", "stem", "inline", "figure", "diagram"}:
            role = "unreadable"
        if role in {"stem", "inline"}:
            role = "stem_inline"
        if role in {"figure", "diagram"}:
            role = "auxiliary_figure"
        latex = _clean_inline_latex(item.get("latex"))
        text = str(item.get("text") or "").strip()[:10000]
        if role == "stem_inline" and not latex and not text:
            role = "unreadable"
        try:
            confidence = float(item.get("confidence") or 0.0)
        except (TypeError, ValueError):
            confidence = 0.0
        results.append(
            {
                "index": media_index,
                "image_no": number,
                "token": token,
                "role": role,
                "latex": latex,
                "text": text,
                "caption": str(item.get("caption") or "").strip()[:500],
                "description": str(item.get("description") or "").strip()[:2000],
                "confidence": max(0.0, min(1.0, confidence)),
            }
        )
    return results
