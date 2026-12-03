"""错题/题库导入解析。

支持 CSV、JSON、XLSX 以及 PDF/DOCX/DOC 文本题；先解析成草稿，不直接落业务表。
PDF/DOCX/DOC 的本地抽取在 ``documents.py``，正式环境可由 jyj 的解析 Job 替换；
这里保留同一套草稿、校对和去重链路。
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from openpyxl import load_workbook
from pydantic import ValidationError

from app.exambank.documents import DocumentBlock, extract_document
from app.exambank.errors import ExamBankError
from app.exambank.grouping import group_subquestions, strip_source_number
from app.exambank.models import ImportFormat, QuestionDraft

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_ROWS = 2000
MAX_OPTIONS = 12
MAX_DOCUMENT_MEDIA_PER_QUESTION = 8
DOCUMENT_FORMATS = {"pdf", "docx", "doc"}
_IMAGE_TOKEN = re.compile(r"\[\[EXAM_IMG_\d{4}\]\]")

HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "question_text": (
        "题干",
        "题目",
        "问题",
        "题目内容",
        "question",
        "question_text",
        "stem",
        "content",
    ),
    "options": ("选项", "选项内容", "choices", "options"),
    "reference_answer": ("答案", "参考答案", "正确答案", "answer", "reference_answer"),
    "analysis": ("解析", "答案解析", "题目解析", "analysis", "explanation"),
    "knowledge_points": (
        "知识点",
        "考点",
        "knowledge_points",
        "knowledge_point",
        "knowledge",
    ),
    "error_types": (
        "易错点",
        "错因",
        "错误类型",
        "易错原因",
        "error_types",
        "error_type",
        "mistake",
    ),
    "difficulty": ("难度", "难易度", "difficulty", "level"),
    "question_type": ("题型", "类型", "question_type", "type"),
    "source": ("来源", "出处", "source", "origin"),
    "source_page": ("页码", "页", "页数", "source_page", "page"),
    "tags": ("标签", "tags", "tag"),
    "source_doc_id": ("文档id", "文档ID", "source_doc_id"),
    "source_chunk_id": ("块id", "块ID", "source_chunk_id"),
    "source_quote": ("原文", "引用", "source_quote"),
}

_ALIAS_TO_CANONICAL: dict[str, str] = {}
for _canonical, _aliases in HEADER_ALIASES.items():
    for _alias in _aliases:
        _ALIAS_TO_CANONICAL[_alias.strip().lower()] = _canonical
    _ALIAS_TO_CANONICAL[_canonical.lower()] = _canonical

_OPTION_HEADER = re.compile(r"^(?:选项|option)?\s*([A-Za-z])$", re.IGNORECASE)
_OPTION_CN = re.compile(r"^(?:选项)?([A-F])$", re.IGNORECASE)

# 文档分题：支持「第1题」「1.」「1、」「1)」；选项只认 A-F 行首。
_QUESTION_START = re.compile(
    r"^\s*(?:第\s*\d{1,3}\s*题\s*[.、．:：]?|\d{1,3}\s*[.、．)）])\s*"
)
# 只认大写 A-F：教材里的小写 a) b) c) 是同一道题的子问，不能当成选项。
_OPTION_LINE = re.compile(r"^\s*([A-F])\s*[.、．)）:：]\s*(.+)$")
_QUESTION_NUMBER = re.compile(
    r"^\s*(?:第\s*(\d{1,3})\s*题|(\d{1,3})\s*[.、．)）])"
)
_ANSWER_KEY_LINE = re.compile(r"^\s*[【\[]?(?:参考)?答案[】\]]?\s*[:：]\s*(.+)$")
_ANSWER_PAIR = re.compile(r"(\d{1,3})\s*[.、．)）:：-]?\s*([A-F])(?![A-Za-z])", re.IGNORECASE)
_FIELD_LINES = {
    "reference_answer": re.compile(r"^\s*[【\[]?(?:参考)?答案[】\]]?\s*[:：]\s*(.*)$"),
    "analysis": re.compile(r"^\s*[【\[]?(?:答案)?解析[】\]]?\s*[:：]\s*(.*)$"),
    "knowledge_points": re.compile(r"^\s*[【\[]?知识点[】\]]?\s*[:：]\s*(.*)$"),
    "error_types": re.compile(r"^\s*[【\[]?易错点[】\]]?\s*[:：]\s*(.*)$"),
    "difficulty": re.compile(r"^\s*[【\[]?难度[】\]]?\s*[:：]\s*(.*)$"),
    "question_type": re.compile(r"^\s*[【\[]?题型[】\]]?\s*[:：]\s*(.*)$"),
}

_DIFFICULTY_MAP = {
    "easy": "easy",
    "简单": "easy",
    "容易": "easy",
    "基础": "easy",
    "低": "easy",
    "medium": "medium",
    "中等": "medium",
    "一般": "medium",
    "中": "medium",
    "hard": "hard",
    "困难": "hard",
    "较难": "hard",
    "难": "hard",
    "高": "hard",
}

_TYPE_MAP = {
    "single_choice": "single_choice",
    "单选题": "single_choice",
    "单选": "single_choice",
    "单项选择": "single_choice",
    "multiple_choice": "multiple_choice",
    "多选题": "multiple_choice",
    "多选": "multiple_choice",
    "true_false": "true_false",
    "判断题": "true_false",
    "判断": "true_false",
    "fill_blank": "fill_blank",
    "填空题": "fill_blank",
    "填空": "fill_blank",
    "short_answer": "short_answer",
    "简答题": "short_answer",
    "简答": "short_answer",
    "解答题": "short_answer",
    "计算题": "short_answer",
    "essay": "essay",
    "作文": "essay",
    "other": "other",
}


@dataclass
class ParsedQuestion:
    """一行解析结果；errors 非空时不能提交。"""

    row_number: int
    draft: QuestionDraft
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    fingerprint: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def valid(self) -> bool:
        return not self.errors


@dataclass
class ParsedImport:
    """一次上传的解析结果。"""

    filename: str
    format: ImportFormat
    items: list[ParsedQuestion] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.items)

    @property
    def valid_count(self) -> int:
        return sum(1 for item in self.items if item.valid)


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return "、".join(_text(item) for item in value if _text(item))
    return str(value).strip()


def _list(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [_text(item) for item in value if _text(item)]
    if isinstance(value, tuple):
        return [_text(item) for item in value if _text(item)]
    text = _text(value)
    if not text:
        return []
    if text.startswith("["):
        try:
            loaded = json.loads(text)
            if isinstance(loaded, list):
                return [_text(item) for item in loaded if _text(item)]
        except json.JSONDecodeError:
            pass
    parts = re.split(r"[,，、;；|/]+", text)
    return [part.strip() for part in parts if part.strip()]


def _options(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        result: list[str] = []
        for item in value:
            if isinstance(item, dict):
                for key in sorted(item, key=str):
                    text = _text(item[key])
                    if text:
                        result.append(text)
            else:
                text = _text(item)
                if text:
                    result.append(text)
        return result[:MAX_OPTIONS]
    if isinstance(value, dict):
        return [_text(value[key]) for key in sorted(value, key=str) if _text(value[key])][
            :MAX_OPTIONS
        ]
    text = _text(value)
    if not text:
        return []
    if text.startswith("["):
        try:
            loaded = json.loads(text)
            if isinstance(loaded, list):
                return _options(loaded)
        except json.JSONDecodeError:
            pass
    return [part.strip() for part in text.split("|") if part.strip()][:MAX_OPTIONS]


def _norm_header(value: Any) -> str:
    return re.sub(r"\s+", "", _text(value)).lower()


def _canonical_header(value: Any) -> str | None:
    normalized = _norm_header(value)
    if not normalized:
        return None
    return _ALIAS_TO_CANONICAL.get(normalized)


def normalize_difficulty(value: Any) -> str:
    """把中文/英文/数字难度统一为 easy|medium|hard。"""
    text = _text(value).lower()
    return _DIFFICULTY_MAP.get(text, "medium")


def normalize_question_type(value: Any) -> str:
    text = _text(value).lower()
    return _TYPE_MAP.get(text, text or "other")


def normalize_tag(value: Any) -> str:
    return re.sub(r"\s+", " ", _text(value)).strip()[:40]


def question_fingerprint(draft: QuestionDraft) -> str:
    """内容指纹：题干 + 选项；用于 C12 去重，不看答案版本。"""
    normalized_text = re.sub(r"[\s\u3000]+", "", draft.question_text).strip().lower()
    normalized_options = [
        re.sub(r"[\s\u3000]+", "", option).strip().lower() for option in draft.options
    ]
    payload = normalized_text + "\n" + "\n".join(normalized_options)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _record_from_row(
    raw: Mapping[str, Any],
    header_map: Mapping[str, str],
    option_headers: Mapping[int, str],
) -> dict[str, Any]:
    record: dict[str, Any] = {}
    for canonical, source_header in header_map.items():
        record[canonical] = raw.get(source_header)
    if option_headers:
        record["options"] = [
            raw.get(header) for _, header in sorted(option_headers.items())
        ]
    return record


def _record_from_json(item: Mapping[str, Any]) -> dict[str, Any]:
    record: dict[str, Any] = {}
    for key, value in item.items():
        canonical = _canonical_header(key)
        if canonical is None:
            continue
        record[canonical] = value
    return record


def _build_question(record: Mapping[str, Any], row_number: int) -> tuple[QuestionDraft | None, list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    question_text = _text(record.get("question_text"))
    if not question_text:
        errors.append("缺少题干")

    options = _options(record.get("options"))
    if len(options) > MAX_OPTIONS:
        warnings.append(f"选项超过 {MAX_OPTIONS} 个，已截断")
        options = options[:MAX_OPTIONS]

    try:
        draft = QuestionDraft(
            question_text=question_text,
            options=options,
            reference_answer=_text(record.get("reference_answer")),
            analysis=_text(record.get("analysis")),
            knowledge_points=_list(record.get("knowledge_points")),
            error_types=_list(record.get("error_types")),
            difficulty=normalize_difficulty(record.get("difficulty")),
            question_type=normalize_question_type(record.get("question_type")),
            source=_text(record.get("source")),
            source_page=_text(record.get("source_page")),
            source_doc_id=_text(record.get("source_doc_id")),
            source_chunk_id=_text(record.get("source_chunk_id")),
            source_quote=_text(record.get("source_quote")),
            tags=_list(record.get("tags")),
        )
    except ValidationError as exc:
        for error in exc.errors():
            location = ".".join(str(part) for part in error.get("loc", ()))
            errors.append(f"{location}: {error.get('msg', '格式不正确')}")
        return None, errors, warnings

    if not draft.reference_answer:
        warnings.append("没有参考答案，发布前建议补齐")
    return draft, errors, warnings


def _header_mapping(
    headers: list[Any], mapping: Mapping[str, str] | None
) -> tuple[dict[str, str], dict[int, str]]:
    """返回 canonical -> 原表头，以及选项 A/B/C 的列。"""
    header_map: dict[str, str] = {}
    option_headers: dict[int, str] = {}
    explicit: dict[str, str] = {}
    for canonical, header in (mapping or {}).items():
        canonical_key = _canonical_header(canonical)
        if canonical_key is None:
            raise ExamBankError(f"未知的字段映射: {canonical}")
        explicit[canonical_key] = str(header)

    for header in headers:
        text = _text(header)
        if not text:
            continue
        match = _OPTION_HEADER.match(text)
        if match:
            letter = match.group(1).upper()
            if letter in "ABCDEF":
                option_headers[ord(letter) - ord("A")] = text
                continue
        canonical = _canonical_header(text)
        if canonical and canonical not in header_map:
            header_map[canonical] = text
    for canonical, header in explicit.items():
        if header not in {_text(item) for item in headers}:
            raise ExamBankError(f"字段映射的列不存在: {header}")
        header_map[canonical] = header
    return header_map, option_headers


def _require_question_header(header_map: Mapping[str, str]) -> None:
    if "question_text" not in header_map:
        raise ExamBankError("缺少题干列；请使用「题干」或提供 mapping")


def _parse_csv(
    data: bytes, mapping: Mapping[str, str] | None
) -> tuple[list[Any], list[list[Any]]]:
    text: str | None = None
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ExamBankError("CSV 编码无法识别，请使用 UTF-8 或 GB18030")
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    rows = [list(row) for row in reader]
    if not rows:
        raise ExamBankError("CSV 是空文件")
    headers = rows[0]
    _header_mapping(headers, mapping)
    return headers, rows[1:]


def _parse_xlsx(
    data: bytes, mapping: Mapping[str, str] | None
) -> tuple[list[Any], list[list[Any]]]:
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # openpyxl 的异常类型随版本变化，统一转域错误
        raise ExamBankError(f"XLSX 无法读取: {exc}") from exc
    sheet = workbook.active
    iterator = sheet.iter_rows(values_only=True)
    headers: list[Any] | None = None
    rows: list[list[Any]] = []
    for row in iterator:
        values = list(row)
        if headers is None:
            if any(_text(value) for value in values):
                headers = values
            continue
        if any(_text(value) for value in values):
            rows.append(values)
    workbook.close()
    if headers is None:
        raise ExamBankError("XLSX 没有表头")
    _header_mapping(headers, mapping)
    return headers, rows


def _json_rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, Mapping)]
    if isinstance(payload, Mapping):
        for key in ("questions", "items", "data", "rows"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, Mapping)]
        if any(_canonical_header(key) for key in payload):
            return [payload]
    raise ExamBankError("JSON 必须是对象数组，或包含 questions/items/data 的对象")


_INLINE_QUESTION = re.compile(
    r"(?<![\dA-Za-z])(?:\d{1,2}-\d{1,2}\s*(?:[（(]\d{1,2}[)）])?|(?<=\n)[ \t]*[（(]\d{1,2}[)）])"
)
_PAGE_REFERENCE = re.compile(
    r"(?:见|参见|参考|详见)\s*(?:第\s*)?(?:\d{1,4}\s*页|P\s*\d+|Page\s*\d+)",
    re.IGNORECASE,
)


def _split_inline_questions(text: str) -> list[str]:
    """切分教材式的行内题号，如 ``3-1 (4)``、``(5)``、``3-2``。

    Word 里的习题集经常把多个小问放在同一段，只有 ``(4)``/``(5)`` 这类
    编号，没有换行。仅靠行首 ``1.`` 会整篇变成一道题，所以这里按行内
    编号再切一次；编号前的标题/页眉丢弃，编号本身保留在题干里。

    注意：不在这里丢弃 ``见P29 (8)`` 这类页码引用。它可能是书的页码，
    也可能是题号；宁可多保留一段让用户确认，也不能静默漏题。
    """
    matches = list(_INLINE_QUESTION.finditer(text))
    if len(matches) < 2:
        return []
    spans = [
        (match.start(), matches[index + 1].start() if index + 1 < len(matches) else len(text))
        for index, match in enumerate(matches)
    ]
    parts: list[str] = []
    skip: set[int] = set()
    for index, (start, end) in enumerate(spans):
        if index in skip:
            continue
        part = text[start:end].strip()
        if not part:
            continue
        if re.fullmatch(r"\d{1,2}-\d{1,2}", part) and index + 1 < len(spans):
            next_start, next_end = spans[index + 1]
            parts.append(f"{part} {text[next_start:next_end].strip()}")
            skip.add(index + 1)
        else:
            parts.append(part)
    return [part for part in parts if part]


def _split_document_questions(text: str) -> list[str]:
    """把一页/一段文本切成题目块；无题号时按空行兜底。"""
    lines = text.splitlines()
    starts = [index for index, line in enumerate(lines) if _QUESTION_START.match(line)]
    if starts:
        segments: list[str] = []
        for position, start in enumerate(starts):
            end = starts[position + 1] if position + 1 < len(starts) else len(lines)
            segment = "\n".join(lines[start:end]).strip()
            if segment:
                segments.append(segment)
        if len(segments) > 1:
            return segments

    inline_segments = _split_inline_questions(text)
    if len(inline_segments) > 1:
        return inline_segments

    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    if len(paragraphs) > 1:
        return paragraphs
    return [text.strip()] if text.strip() else []


def _extract_answer_key(text: str) -> tuple[dict[str, str], str]:
    """提取「答案：1.B 2.C」式答案区，并把它从正文里移除。"""
    answers: dict[str, str] = {}
    kept: list[str] = []
    for line in text.splitlines():
        match = _ANSWER_KEY_LINE.match(line.strip())
        if match:
            pairs = _ANSWER_PAIR.findall(match.group(1))
            if len(pairs) >= 2:
                for number, letter in pairs:
                    answers[str(int(number))] = letter.upper()
                continue
        kept.append(line)
    return answers, "\n".join(kept)


def _strip_page_furniture(blocks: list[DocumentBlock]) -> list[DocumentBlock]:
    """去掉多页 PDF 重复的页眉/页脚，保留正文和答案区。"""
    pages = {block.page for block in blocks if block.page is not None}
    if len(pages) < 2:
        return blocks
    first = Counter()
    last = Counter()
    for block in blocks:
        lines = [line.strip() for line in block.text.splitlines() if line.strip()]
        if not lines:
            continue
        first[lines[0]] += 1
        last[lines[-1]] += 1
    furniture = {
        line
        for line, count in (*first.items(), *last.items())
        if count >= 2 and len(line) <= 80 and not _QUESTION_START.match(line)
    }
    if not furniture:
        return blocks
    cleaned: list[DocumentBlock] = []
    for block in blocks:
        lines = block.text.splitlines()
        while lines and lines[0].strip() in furniture:
            lines.pop(0)
        while lines and lines[-1].strip() in furniture:
            lines.pop()
        text = "\n".join(lines).strip()
        if text:
            cleaned.append(
                DocumentBlock(
                    index=block.index,
                    page=block.page,
                    text=text,
                    char_start=block.char_start,
                    char_end=block.char_end,
                )
            )
    return cleaned


def _clean_media_text(text: str) -> str:
    """去掉图片 token，保留题干的正常换行。"""
    clean = _IMAGE_TOKEN.sub("", text)
    clean = re.sub(r"[ \t]+\n", "\n", clean)
    clean = re.sub(r"\n{3,}", "\n\n", clean)
    return clean.strip()


def _extract_embedded_media(
    text: str, image_paths: Mapping[str, str] | None
) -> tuple[str, list[dict[str, Any]]]:
    """识别文档图片 token 并保留 token，后续由 AI 判断图是题干还是附图。"""
    if not image_paths:
        return text, []
    media: list[dict[str, Any]] = []
    for match in _IMAGE_TOKEN.finditer(text):
        path = image_paths.get(match.group(0))
        if not path or not Path(path).is_file():
            continue
        if len(media) >= MAX_DOCUMENT_MEDIA_PER_QUESTION:
            break
        media.append(
            {
                "kind": "image",
                "path": path,
                "role": "figure",
                "token": match.group(0),
            }
        )
    return text, media


def _parse_document_block(
    block: DocumentBlock,
    *,
    document_id: str,
    filename: str,
    row_number: int,
    image_paths: Mapping[str, str] | None = None,
) -> ParsedQuestion:
    """从一段文本里抽题干、选项和答案字段，再复用统一的草稿构建器。"""
    media_text, media = _extract_embedded_media(block.text, image_paths)
    question_lines: list[str] = []
    option_lines: list[str] = []
    values: dict[str, list[str]] = {
        "reference_answer": [],
        "analysis": [],
        "knowledge_points": [],
        "error_types": [],
        "difficulty": [],
        "question_type": [],
    }
    section = "question"
    for raw_line in media_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        option_match = _OPTION_LINE.match(line)
        if option_match and section in {"question", "options"}:
            section = "options"
            option_lines.append(option_match.group(2).strip())
            continue

        field_name = next(
            (name for name, pattern in _FIELD_LINES.items() if pattern.match(line)),
            None,
        )
        if field_name:
            section = field_name
            value = _FIELD_LINES[field_name].match(line).group(1).strip()  # type: ignore[union-attr]
            if value:
                values[field_name].append(value)
            continue

        if section == "question":
            question_lines.append(line)
        elif section == "options":
            if option_lines:
                option_lines[-1] = f"{option_lines[-1]} {line}".strip()
            else:
                question_lines.append(line)
        else:
            values[section].append(line)

    raw_question = "\n".join(question_lines).strip()
    raw_question, raw_question_no = strip_source_number(raw_question)
    raw_question = _QUESTION_START.sub("", raw_question, count=1).strip()
    raw_options = option_lines[:MAX_OPTIONS]
    question_text = _clean_media_text(raw_question)
    if not question_text:
        question_text = _clean_media_text(media_text)[:10000]
    options = [_clean_media_text(option) for option in raw_options]

    type_text = values["question_type"][0] if values["question_type"] else ""
    if not type_text:
        type_text = "single_choice" if len(options) >= 2 else "short_answer"
    record: dict[str, Any] = {
        "question_text": question_text,
        "options": options,
        "reference_answer": "\n".join(values["reference_answer"]).strip(),
        "analysis": "\n".join(values["analysis"]).strip(),
        "knowledge_points": _list("、".join(values["knowledge_points"])),
        "error_types": _list("、".join(values["error_types"])),
        "difficulty": values["difficulty"][0] if values["difficulty"] else "medium",
        "question_type": type_text,
        "source": filename,
        "source_page": str(block.page) if block.page is not None else "",
        "source_doc_id": document_id,
        "source_chunk_id": f"{document_id[:16]}-p{block.page or 0}-{block.index}",
        "source_quote": _text(_clean_media_text(media_text))[:2000],
    }
    draft, errors, warnings = _build_question(record, row_number)
    reference = _PAGE_REFERENCE.search(_clean_media_text(media_text))
    if reference:
        warnings.append(
            f"疑似页码引用（{reference.group(0)}），已保留为单独题目；"
            "请确认它是题目还是引用，避免漏题或误收。"
        )
    if draft is None:
        draft = QuestionDraft(question_text=question_text or "（空题干）")
    draft.raw_text = raw_question[:20000]
    draft.raw_options = raw_options
    draft.source_question_no = raw_question_no[:80]
    if media:
        draft.media = [*draft.media, *media][:MAX_DOCUMENT_MEDIA_PER_QUESTION]
        if not question_text.strip() or question_text.strip() in {"图", "如图", "（空题干）"}:
            draft.question_text = "（图片题，请结合附图识别或人工补录题干）"
        warnings.append(
            f"已附带文档内嵌图片 {len(media)} 张；请点「AI 分析图片」区分题干公式和附图。"
        )
    return ParsedQuestion(
        row_number=row_number,
        draft=draft,
        errors=errors,
        warnings=warnings,
        fingerprint=question_fingerprint(draft) if not errors else "",
        raw={
            "page": block.page,
            "document_id": document_id,
            "text": _text(_clean_media_text(media_text))[:2000],
        },
    )


def _group_parsed_items(items: list[ParsedQuestion]) -> list[ParsedQuestion]:
    """把同一大题的 a)/b)/c) 行合并回第一题，保留首条记录。"""
    if len(items) < 2:
        return items
    drafts = [item.draft for item in items]
    grouped = group_subquestions(drafts)
    keep = {id(draft) for draft in grouped}
    result = [item for item in items if id(item.draft) in keep]
    for index, item in enumerate(result, start=1):
        item.row_number = index
        item.fingerprint = question_fingerprint(item.draft) if not item.errors else ""
    return result


def _parse_document_import(
    filename: str,
    data: bytes,
    fmt: str,
    media_dir: Path | None = None,
) -> ParsedImport:
    extraction = extract_document(filename, data, media_dir=media_dir)
    parsed = ParsedImport(filename=filename, format=extraction.format)  # type: ignore[arg-type]
    blocks = _strip_page_furniture(list(extraction.blocks))
    answers: dict[str, str] = {}
    cleaned_blocks: list[DocumentBlock] = []
    # 先收全篇答案区，避免答案页排在题目页之后时拿不到答案。
    for block in blocks:
        block_answers, text = _extract_answer_key(block.text)
        answers.update(block_answers)
        if text.strip():
            cleaned_blocks.append(
                DocumentBlock(
                    index=block.index,
                    page=block.page,
                    text=text,
                    char_start=block.char_start,
                    char_end=block.char_end,
                )
            )

    row_number = 0
    for block in cleaned_blocks:
        for segment in _split_document_questions(block.text):
            if not segment.strip():
                continue
            segment_block = DocumentBlock(
                index=block.index,
                page=block.page,
                text=segment,
                char_start=block.char_start,
                char_end=block.char_end,
            )
            row_number += 1
            if row_number > MAX_ROWS:
                raise ExamBankError(f"单批最多 {MAX_ROWS} 行")
            item = _parse_document_block(
                segment_block,
                document_id=extraction.document_id,
                filename=filename,
                row_number=row_number,
                image_paths=extraction.images,
            )
            if not item.draft.reference_answer:
                number_match = _QUESTION_NUMBER.match(segment)
                if number_match:
                    raw_number = next((g for g in number_match.groups() if g), "")
                    number = str(int(raw_number)) if raw_number else ""
                    if number and number in answers:
                        item.draft.reference_answer = answers[number]
                        item.warnings.append(f"答案来自答案区：第 {number} 题")
            parsed.items.append(item)
    if not parsed.items:
        raise ExamBankError(f"{fmt.upper()} 里没有识别到题目")
    parsed.items = _group_parsed_items(parsed.items)
    return parsed


def parse_import(
    filename: str,
    data: bytes,
    *,
    format: ImportFormat | None = None,
    mapping: Mapping[str, str] | None = None,
    media_dir: Path | None = None,
) -> ParsedImport:
    """解析上传文件；格式错误抛 ``ExamBankError``，行级错误留在结果里。"""
    if len(data) > MAX_FILE_BYTES:
        raise ExamBankError(f"文件超过 {MAX_FILE_BYTES // (1024 * 1024)}MB 限制")
    suffix = Path(filename).suffix.lower().lstrip(".")
    fmt = (format or suffix or "").lower()
    if fmt not in {"csv", "json", "xlsx", *DOCUMENT_FORMATS}:
        raise ExamBankError("只支持 CSV、JSON、XLSX、PDF、DOCX、DOC")

    if fmt in DOCUMENT_FORMATS:
        try:
            return _parse_document_import(filename, data, fmt, media_dir=media_dir)
        except ExamBankError:
            raise
        except Exception as exc:
            raise ExamBankError(f"文档解析失败: {exc}") from exc

    parsed = ParsedImport(filename=filename, format=fmt)  # type: ignore[arg-type]
    try:
        if fmt == "json":
            text: str | None = None
            for encoding in ("utf-8-sig", "gb18030"):
                try:
                    text = data.decode(encoding)
                    break
                except UnicodeDecodeError:
                    continue
            if text is None:
                raise ExamBankError("JSON 编码无法识别")
            payload = json.loads(text)
            raw_items = _json_rows(payload)
            if len(raw_items) > MAX_ROWS:
                raise ExamBankError(f"单批最多 {MAX_ROWS} 行")
            for index, item in enumerate(raw_items, start=1):
                record = _record_from_json(item)
                draft, errors, warnings = _build_question(record, index)
                if draft is None:
                    draft = QuestionDraft(question_text=_text(record.get("question_text")) or "（空题干）")
                parsed.items.append(
                    ParsedQuestion(
                        row_number=index,
                        draft=draft,
                        errors=errors,
                        warnings=warnings,
                        fingerprint=question_fingerprint(draft) if not errors else "",
                        raw=dict(item),
                    )
                )
        else:
            if fmt == "csv":
                headers, rows = _parse_csv(data, mapping)
            else:
                headers, rows = _parse_xlsx(data, mapping)
            header_map, option_headers = _header_mapping(headers, mapping)
            _require_question_header(header_map)
            if len(rows) > MAX_ROWS:
                raise ExamBankError(f"单批最多 {MAX_ROWS} 行")
            for index, row in enumerate(rows, start=1):
                raw = {
                    _text(header): row[column] if column < len(row) else ""
                    for column, header in enumerate(headers)
                }
                record = _record_from_row(raw, header_map, option_headers)
                draft, errors, warnings = _build_question(record, index)
                if draft is None:
                    draft = QuestionDraft(question_text=_text(record.get("question_text")) or "（空题干）")
                parsed.items.append(
                    ParsedQuestion(
                        row_number=index,
                        draft=draft,
                        errors=errors,
                        warnings=warnings,
                        fingerprint=question_fingerprint(draft) if not errors else "",
                        raw=raw,
                    )
                )
    except ExamBankError:
        raise
    except json.JSONDecodeError as exc:
        raise ExamBankError(f"JSON 格式错误: {exc}") from exc
    except Exception as exc:
        raise ExamBankError(f"导入文件解析失败: {exc}") from exc

    if not parsed.items:
        raise ExamBankError("文件里没有可解析的题目行")
    return parsed
