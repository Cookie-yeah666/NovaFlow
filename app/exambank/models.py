"""错题/题库域的稳定契约。

D1 先把这些结构冻结，后续 jyj 的解析/导出适配器和 wxy 的页面都只依赖
这里；不要在路由里临时拼字段。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.exambank.latex import normalize_math_text

ImportKind = Literal["wrong", "bank"]
ImportFormat = Literal["csv", "json", "xlsx", "pdf", "docx", "doc", "image"]
ImportStatus = Literal["preview", "committed", "cancelled"]
QuestionStatus = Literal["draft", "published", "withdrawn", "archived"]
TagType = Literal[
    "knowledge_point",
    "error_type",
    "difficulty",
    "source",
    "custom",
    "bank_collection",
]
Difficulty = Literal["easy", "medium", "hard"]


class QuestionDraft(BaseModel):
    """单道题的规范输入；导入、校对和手工新增共用。"""

    @field_validator("question_text", "reference_answer", "analysis", mode="before")
    @classmethod
    def _normalize_math(cls, value: object) -> object:
        return normalize_math_text(value) if isinstance(value, str) else value

    question_text: str = Field(min_length=1, max_length=10000)
    # 保留带图片 token 的原始题干/选项，供 AI 判断图片角色后原位替换。
    raw_text: str = Field(default="", max_length=20000)
    raw_options: list[str] = Field(default_factory=list, max_length=12)
    options: list[str] = Field(default_factory=list, max_length=12)
    reference_answer: str = Field(default="", max_length=10000)
    analysis: str = Field(default="", max_length=20000)
    knowledge_points: list[str] = Field(default_factory=list, max_length=30)
    error_types: list[str] = Field(default_factory=list, max_length=20)
    difficulty: str = Field(default="medium", max_length=20)
    question_type: str = Field(default="other", max_length=30)
    source: str = Field(default="", max_length=200)
    source_page: str = Field(default="", max_length=40)
    source_question_no: str = Field(default="", max_length=80)
    continues_previous: bool = False
    continued_on_next: bool = False
    source_doc_id: str = Field(default="", max_length=120)
    source_chunk_id: str = Field(default="", max_length=120)
    source_quote: str = Field(default="", max_length=2000)
    tags: list[str] = Field(default_factory=list, max_length=30)
    media: list[dict[str, Any]] = Field(default_factory=list, max_length=8)


class ImportCreate(BaseModel):
    """JSON 上传请求。

    不强制依赖 ``python-multipart``：前端用 FileReader 转 base64，
    后端解码后仍走同一套解析器。这样本地/离线部署不需要多装依赖。
    """

    filename: str = Field(min_length=1, max_length=240)
    kind: ImportKind = "bank"
    format: ImportFormat | None = None
    content_base64: str = Field(min_length=1)
    mapping: dict[str, str] | None = None
    max_tokens: int = Field(default=32768, ge=2048, le=65536)
    timeout_seconds: int = Field(default=120, ge=30, le=600)


class VisionImportCreate(ImportCreate):
    """整页视觉识别参数；允许用户按页数/题量调整并发与单页额度。"""

    concurrency: int = Field(default=3, ge=1, le=5)
    max_tokens: int = Field(default=32768, ge=2048, le=65536)
    timeout_seconds: int = Field(default=120, ge=30, le=600)


class OcrImageInput(BaseModel):
    """批量图片导入中的单张图片；JSON base64，避免 multipart 依赖。"""

    filename: str = Field(min_length=1, max_length=240)
    content_base64: str = Field(min_length=1)


class OcrBatchCreate(BaseModel):
    """一次提交多张题目图片，后台逐张识别，页面可轮询/离开后回来。"""

    kind: ImportKind = "wrong"
    images: list[OcrImageInput] = Field(min_length=1, max_length=10)
    max_tokens: int = Field(default=32768, ge=2048, le=65536)
    timeout_seconds: int = Field(default=120, ge=30, le=600)


class ImportItemPatch(BaseModel):
    """校对页只允许改内容字段，不允许改 batch/id。"""

    @field_validator("question_text", "reference_answer", "analysis", mode="before")
    @classmethod
    def _normalize_math(cls, value: object) -> object:
        return normalize_math_text(value) if isinstance(value, str) else value

    question_text: str | None = Field(default=None, max_length=10000)
    options: list[str] | None = None
    reference_answer: str | None = Field(default=None, max_length=10000)
    analysis: str | None = Field(default=None, max_length=20000)
    knowledge_points: list[str] | None = None
    error_types: list[str] | None = None
    difficulty: str | None = Field(default=None, max_length=20)
    question_type: str | None = Field(default=None, max_length=30)
    source: str | None = Field(default=None, max_length=200)
    source_page: str | None = Field(default=None, max_length=40)
    source_question_no: str | None = Field(default=None, max_length=80)
    tags: list[str] | None = None


class QuestionCreate(QuestionDraft):
    """手工新增题库题。"""

    kind: ImportKind = "bank"


class TagCreate(BaseModel):
    tag_type: TagType
    name: str = Field(min_length=1, max_length=40)


class QuestionFormatUpdate(BaseModel):
    """只重排题干/答案的 LaTeX，不改变业务字段。"""

    @field_validator("question_text", "reference_answer", mode="before")
    @classmethod
    def _normalize_math(cls, value: object) -> object:
        return normalize_math_text(value) if isinstance(value, str) else value

    question_text: str = Field(default="", max_length=10000)
    reference_answer: str = Field(default="", max_length=10000)


class AttemptCreate(BaseModel):
    """一次作答事件；客户端可带 event_id 做幂等重试。"""

    question_id: str = Field(min_length=1, max_length=80)
    answer_text: str = Field(default="", max_length=4000)
    is_correct: bool | None = None
    score: float | None = Field(default=None, ge=0, le=1)
    error_type: str = Field(default="", max_length=80)
    source: str = Field(default="practice", max_length=40)
    event_id: str | None = Field(default=None, max_length=80)


class ExportCreate(BaseModel):
    """勾选题目导出；PDF/DOCX 同步生成。"""

    question_ids: list[str] = Field(min_length=1, max_length=100)
    format: Literal["pdf", "docx"] = "pdf"
    title: str = Field(default="错题整理", max_length=80)
    include_answer: bool = True
    include_analysis: bool = True
    include_meta: bool = True
    include_original: bool = True
    original_position: Literal["before", "after"] = "after"
    ai_answers: bool = False


class QuestionStatusUpdate(BaseModel):
    status: QuestionStatus
    reason: str = Field(default="", max_length=300)


class MatchRun(BaseModel):
    question_id: str = Field(min_length=1, max_length=80)
    limit: int = Field(default=5, ge=1, le=20)


@dataclass(frozen=True)
class DocumentRef:
    """文档引用；jyj 解析器返回，题库保存快照。"""

    document_id: str
    filename: str
    format: str
    page_count: int | None = None
    sha256: str = ""


@dataclass(frozen=True)
class ChunkRef:
    """可定位文本块；页码/字符偏移是 C2/C3 的验收核心。"""

    document_id: str
    chunk_id: str
    page: int | None
    char_start: int
    char_end: int
    text: str


@dataclass(frozen=True)
class CitationRef:
    """回答/解析引用的制度或题目来源。"""

    source: str
    page: int | None = None
    quote: str = ""
    chunk_id: str = ""


@dataclass(frozen=True)
class Job:
    """异步解析/导出任务契约；状态机固定。"""

    job_id: str
    type: str
    status: Literal["queued", "running", "succeeded", "failed", "cancelled"]
    progress: int = 0
    result: dict[str, Any] = field(default_factory=dict)
    error: str = ""


@dataclass(frozen=True)
class ExportJob:
    """导出任务契约；下载地址只在 succeeded 后出现。"""

    export_id: str
    format: str
    status: Literal["queued", "running", "succeeded", "failed", "cancelled"]
    progress: int = 0
    download_url: str = ""
    error: str = ""


@dataclass(frozen=True)
class QuestionRenderModel:
    """导出层唯一需要的渲染模型，避免把数据库行直接塞给模板。"""

    question_id: str
    question_text: str
    options: list[str]
    reference_answer: str
    analysis: str
    knowledge_points: list[str]
    difficulty: str
    source: str = ""
    source_page: str = ""
    media: list[dict[str, Any]] = field(default_factory=list)
