"""Stable literature-domain errors."""

from __future__ import annotations

from typing import Any

from app.core.exceptions import CampusAgentError


class LiteratureError(CampusAgentError):
    code = "literature_error"
    status_code = 500
    message = "文献服务暂时不可用"


class LiteratureInputError(LiteratureError):
    code = "literature_invalid_input"
    status_code = 400
    message = "文献输入不完整或格式不正确"


class LiteraturePaperNotFoundError(LiteratureError):
    code = "literature_paper_not_found"
    status_code = 404
    message = "论文不存在"


class LiteratureNoteNotFoundError(LiteratureError):
    code = "literature_note_not_found"
    status_code = 404
    message = "阅读笔记不存在"


class LiteratureHighlightNotFoundError(LiteratureError):
    code = "literature_highlight_not_found"
    status_code = 404
    message = "高亮批注不存在"


class LiteratureAnnotationNotFoundError(LiteratureError):
    code = "literature_annotation_not_found"
    status_code = 404
    message = "PDF 批注不存在"


class LiteratureStoreError(LiteratureError):
    code = "literature_store_unavailable"
    status_code = 503
    message = "文献库暂时无法读取，请稍后重试"

    def __init__(
        self,
        message: str | None = None,
        *,
        detail: Any = None,
    ) -> None:
        super().__init__(message, detail=detail)


class LiteratureAIConfigurationError(LiteratureError):
    code = "literature_ai_not_configured"
    status_code = 503
    message = "AI 翻译与查词尚未配置；收藏、笔记和证据表仍可使用"


class LiteratureAITimeoutError(LiteratureError):
    code = "literature_ai_timeout"
    status_code = 504
    message = "AI 响应超时，请缩短原文后重试"


class LiteratureAIUnavailableError(LiteratureError):
    code = "literature_ai_unavailable"
    status_code = 502
    message = "AI 翻译服务暂时不可用，请稍后重试"


class LiteratureAIInvalidResponseError(LiteratureError):
    code = "literature_ai_invalid_response"
    status_code = 502
    message = "AI 返回内容不完整，请重新请求"


class LiteratureTranslationQualityError(LiteratureError):
    code = "literature_translation_quality_failed"
    status_code = 502
    message = "译文为空、疑似截断或异常重复，未保存为完成状态"


class LiteratureTranslationJobNotFoundError(LiteratureError):
    code = "literature_translation_job_not_found"
    status_code = 404
    message = "翻译任务不存在"


class LiteratureTranslationCapacityError(LiteratureError):
    code = "literature_translation_capacity_exceeded"
    status_code = 429
    message = "翻译队列已满，请等待现有任务完成"


class LiteratureTranslationJobConflictError(LiteratureError):
    code = "literature_translation_job_conflict"
    status_code = 409
    message = "翻译任务状态已变化，不能执行当前操作"


class LiteratureTranslationChunkError(LiteratureError):
    code = "literature_translation_chunk_failed"
    status_code = 502
    message = "翻译分段失败"


class ExternalLiteratureUnavailableError(LiteratureError):
    code = "external_literature_unavailable"
    status_code = 503
    message = "外部论文数据库暂时不可用，请改用本地检索"


class ExternalLiteratureInvalidResponseError(LiteratureError):
    code = "external_literature_invalid_response"
    status_code = 502
    message = "外部论文数据库返回格式异常"
