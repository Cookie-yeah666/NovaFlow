"""资料知识库领域错误。

路由层把 :class:`LibraryError` 统一转成协议要求的错误结构：

.. code-block:: json

    {"code": "stable_machine_code", "message": "可直接展示给用户的中文说明", "detail": {}}

HTTP 400 输入问题、404 不存在、409 状态冲突、503 可选依赖未配置。
"""

from __future__ import annotations

from typing import Any


class LibraryError(Exception):
    """带稳定机器码的资料库错误。"""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        detail: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.detail = detail or {}

    def as_payload(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "detail": self.detail}


def unsupported_format(filename: str) -> LibraryError:
    return LibraryError(
        "unsupported_format",
        "暂不支持该格式；请导入 PDF、DOC、DOCX、TXT、MD 或 HTML",
        detail={"filename": filename},
    )


def file_too_large(size_bytes: int, max_bytes: int) -> LibraryError:
    return LibraryError(
        "file_too_large",
        f"文件超过 {max_bytes // (1024 * 1024)} MB，当前 {size_bytes / (1024 * 1024):.1f} MB",
        detail={"size_bytes": size_bytes, "max_bytes": max_bytes},
    )


def invalid_base64() -> LibraryError:
    return LibraryError("invalid_base64", "文件内容不是合法 base64")


def empty_document(filename: str) -> LibraryError:
    return LibraryError(
        "empty_document",
        "文件没有可读取的文字",
        detail={"filename": filename},
    )


def unreadable_image(filename: str) -> LibraryError:
    return LibraryError(
        "unreadable_image",
        "无法读取这张图片",
        detail={"filename": filename},
    )


def parse_failed(filename: str, reason: str) -> LibraryError:
    return LibraryError(
        "parse_failed",
        f"文件解析失败：{reason}",
        detail={"filename": filename},
    )


def document_not_found(document_id: str) -> LibraryError:
    return LibraryError(
        "document_not_found",
        "资料不存在",
        status_code=404,
        detail={"document_id": document_id},
    )


def page_not_found(document_id: str, page: int) -> LibraryError:
    return LibraryError(
        "page_not_found",
        "页面预览不存在",
        status_code=404,
        detail={"document_id": document_id, "page": page},
    )


def invalid_page_path() -> LibraryError:
    return LibraryError("invalid_page_path", "资料路径不合法", status_code=400)


def annotation_empty() -> LibraryError:
    return LibraryError("annotation_empty", "批注内容不能为空")


def invalid_style(style: str) -> LibraryError:
    return LibraryError(
        "invalid_style",
        "不支持的标注样式",
        detail={"style": style},
    )


def invalid_color(color: str) -> LibraryError:
    return LibraryError(
        "invalid_color",
        "不支持的高亮颜色",
        detail={"color": color},
    )


def invalid_anchor(reason: str) -> LibraryError:
    return LibraryError(
        "invalid_anchor",
        f"原文位置无效：{reason}",
        detail={"reason": reason},
    )


def annotation_not_found(annotation_id: str) -> LibraryError:
    return LibraryError(
        "annotation_not_found",
        "这条批注不存在或已被删除",
        status_code=404,
        detail={"annotation_id": annotation_id},
    )


def model_not_configured() -> LibraryError:
    return LibraryError(
        "model_not_configured",
        "请先在模型设置中配置并启用可用模型，再使用 AI 讲解",
        status_code=409,
    )


def model_failed(reason: str) -> LibraryError:
    return LibraryError(
        "model_failed",
        f"模型调用失败：{reason}",
        status_code=503,
        detail={"reason": reason},
    )
