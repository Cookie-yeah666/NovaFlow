from __future__ import annotations

import re
import base64
from typing import Any, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.deps import get_container
from app.desktop.resource_urls import sign_runtime_resource
from app.library.errors import (
    LibraryError,
    model_failed,
    model_not_configured,
)

router = APIRouter(prefix="/library", tags=["课程资料库"])


def _library():
    return get_container().library


def _owner(user: AuthUser) -> str:
    """资料库所属用户。

    与协议 4.1 一致：owner_id = student_id or user_id。
    底座落地后这里改为 ``from app.auth.identity import owner_id``。
    """
    return user.student_id or user.user_id


def _signed_library_document(payload: dict[str, Any], document_id: str) -> dict[str, Any]:
    for block in payload.get("blocks", []):
        for run in block.get("runs", []):
            image = str(run.get("image") or "")
            if image:
                run["image_url"] = sign_runtime_resource(
                    f"/api/v1/library/documents/{document_id}/assets/{image}"
                )
    pages = []
    for page in range(1, int(payload.get("page_count") or 0) + 1):
        pages.append(
            {
                "page": page,
                "url": sign_runtime_resource(
                    f"/api/v1/library/documents/{document_id}/pages/{page}"
                ),
            }
        )
    payload["page_urls"] = pages
    return payload


def _error(exc: LibraryError) -> JSONResponse:
    """把领域错误转成协议 4.2 的 ``{code, message, detail}`` 结构。"""
    return JSONResponse(status_code=exc.status_code, content=exc.as_payload())


# PORT-ADAPTER: AI 调用目前仍借道 LearningService。底座提供 app.core.ai.AIClient
# 之后，只需替换下面两个函数，路由与业务代码都不用改。
def _ai_credentials(owner: str) -> dict[str, str] | None:
    return get_container().learning.credentials(owner)


def _ai_chat(
    credentials: dict[str, str],
    messages: list[dict[str, Any]],
    *,
    max_tokens: int,
) -> str:
    return str(
        get_container().learning._chat(
            credentials,
            messages=messages,
            max_tokens=max_tokens,
            timeout_seconds=120,
        )
    )


def _vision_ocr_if_needed(owner: str, document: dict[str, Any]) -> dict[str, Any]:
    total_text = sum(len(str(block.get("text") or "")) for block in document.get("blocks", []))
    pages = document.get("page_images") or []
    if document.get("format") != "pdf" or total_text >= 40 or not pages:
        return document
    credentials = _ai_credentials(owner)
    if not credentials:
        return document
    blocks = list(document.get("blocks") or [])
    warnings = list(document.get("warnings") or [])
    recognized_pages = 0
    for page_number, _ in enumerate(pages, start=1):
        try:
            path = _library().page_path(owner, document["document_id"], page_number)
            encoded = base64.b64encode(path.read_bytes()).decode("ascii")
            text = _ai_chat(
                credentials,
                [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": (
                                    "逐行转写这一页论文/教材原文，保留中文、英文、"
                                    "数字、标题和列表结构。不要总结，不要补写，"
                                    "不要输出 Markdown 代码围栏。无法辨认处标记 [无法识别]。"
                                ),
                            },
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{encoded}"
                                },
                            },
                        ],
                    }
                ],
                max_tokens=4096,
            )
        except Exception as exc:
            warnings.append(f"第 {page_number} 页视觉识别失败：{exc}")
            continue
        lines = [line.strip() for line in str(text).splitlines() if line.strip()]
        if not lines:
            continue
        recognized_pages += 1
        for line in lines:
            blocks.append(
                {
                    "page": page_number,
                    "index": len(blocks),
                    "kind": "heading" if len(line) <= 30 and not line.endswith(("。", ".", "；", ";")) else "paragraph",
                    "text": line,
                }
            )
    if recognized_pages:
        warnings = [
            warning for warning in warnings
            if "本地 OCR 不可用" not in warning
        ]
        warnings.append(f"已使用统一模型识别 {recognized_pages} 页扫描内容。")
        return _library().replace_extracted_content(
            owner,
            document["document_id"],
            blocks=blocks,
            warnings=warnings,
            page_count=document.get("page_count"),
        )
    return document


class DocumentUploadRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=240)
    kind: Literal["course", "paper", "article", "note"] = "course"
    content_base64: str = Field(min_length=1)


class AnnotationRequest(BaseModel):
    page: int | None = Field(default=None, ge=1)
    quote: str = Field(default="", max_length=5000)
    note: str = Field(default="", max_length=10000)
    mode: Literal["note", "explain"] = "note"
    # 原文锚点：段落序号 + 段落内字符区间，用于在正文里定位和着色
    block_index: int | None = Field(default=None, ge=0)
    start_offset: int | None = Field(default=None, ge=0)
    end_offset: int | None = Field(default=None, ge=0)
    ranges: list[dict[str, int]] = Field(default_factory=list, max_length=100)
    style: Literal["note", "highlight", "bold"] | None = None
    color: str | None = Field(default=None, max_length=7)


class DocumentQuestionRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


@router.get("/activity/summary", summary="资料阅读统计摘要")
def activity_summary(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    """LibraryActivityPort 的 HTTP 形态。

    CYQ 的成长档案/成就只消费这三个字段，不读取资料库内部结构。
    """
    return _library().activity_summary(_owner(user))


@router.get("/documents")
def list_documents(user: AuthUser = Depends(get_current_user)) -> dict:
    return {"items": _library().list_documents(_owner(user))}


@router.post("/documents")
def upload_document(
    payload: DocumentUploadRequest,
    user: AuthUser = Depends(get_current_user),
):
    try:
        document = _library().ingest(
            _owner(user),
            filename=payload.filename,
            kind=payload.kind,
            content_base64=payload.content_base64,
        )
        return _vision_ocr_if_needed(_owner(user), document)
    except LibraryError as exc:
        return _error(exc)


@router.get("/documents/{document_id}")
def get_document(
    document_id: str,
    user: AuthUser = Depends(get_current_user),
):
    try:
        payload = _library().get_document(_owner(user), document_id)
        return _signed_library_document(payload, document_id)
    except LibraryError as exc:
        return _error(exc)


@router.delete("/documents/{document_id}")
def delete_document(
    document_id: str,
    user: AuthUser = Depends(get_current_user),
):
    """删除一本教材（连同它的笔记、标注和页面图/插图文件）。"""
    try:
        return _library().delete_document(_owner(user), document_id)
    except LibraryError as exc:
        return _error(exc)


@router.get("/documents/{document_id}/pages/{page}")
def get_page_image(
    document_id: str,
    page: int,
    user: AuthUser = Depends(get_current_user),
):
    try:
        path = _library().page_path(_owner(user), document_id, page)
    except LibraryError as exc:
        return _error(exc)
    if not path.exists():
        return _error(
            LibraryError(
                "page_file_missing",
                "页面预览文件不存在，请重新导入该资料",
                status_code=404,
                detail={"document_id": document_id, "page": page},
            )
        )
    return FileResponse(path, media_type="image/png")


@router.get("/documents/{document_id}/assets/{asset_name}")
def get_document_asset(
    document_id: str,
    asset_name: str,
    user: AuthUser = Depends(get_current_user),
):
    """文档里按原文位置嵌入的插图。"""
    try:
        path = _library().asset_path(_owner(user), document_id, asset_name)
    except LibraryError as exc:
        return _error(exc)
    return FileResponse(path, media_type="image/png")


@router.post("/documents/{document_id}/annotations")
def create_annotation(
    document_id: str,
    payload: AnnotationRequest,
    user: AuthUser = Depends(get_current_user),
):
    owner = _owner(user)
    if payload.mode == "explain":
        return _explain_annotation(owner, document_id, payload)
    try:
        return _library().add_annotation(
            owner,
            document_id,
            page=payload.page,
            quote=payload.quote,
            note=payload.note,
            style=payload.style or "note",
            color=payload.color,
            block_index=payload.block_index,
            start_offset=payload.start_offset,
            end_offset=payload.end_offset,
            ranges=payload.ranges,
            mode="note",
        )
    except LibraryError as exc:
        return _error(exc)


@router.delete("/documents/{document_id}/annotations/{annotation_id}")
def delete_annotation(
    document_id: str,
    annotation_id: str,
    user: AuthUser = Depends(get_current_user),
):
    try:
        return _library().delete_annotation(_owner(user), document_id, annotation_id)
    except LibraryError as exc:
        return _error(exc)


def _explain_annotation(
    owner: str,
    document_id: str,
    payload: AnnotationRequest,
):
    try:
        document = _library().get_document(owner, document_id)
    except LibraryError as exc:
        return _error(exc)

    credentials = _ai_credentials(owner)
    if not credentials:
        return _error(model_not_configured())

    page_text = ""
    if payload.page:
        page_text = "\n".join(
            block["text"]
            for block in document["blocks"]
            if block.get("page") == payload.page
        )
    prompt = (
        f"资料：{document['filename']}\n"
        f"页码：{payload.page or '无页码'}\n"
        f"选中内容：{payload.quote}\n"
        f"页面上下文：{page_text[:6000]}\n"
        "请用简明中文解释选中内容，指出它在上下文中的作用；"
        "如果上下文不足，明确说明。不要编造资料中不存在的结论。"
    )
    try:
        note = _ai_chat(
            credentials,
            [
                {"role": "system", "content": "你是课程教材讲解助手。"},
                {"role": "user", "content": prompt},
            ],
            max_tokens=1200,
        )
    except Exception as exc:
        return _error(model_failed(str(exc)))

    text = note.strip()
    if not text:
        return _error(model_failed("模型返回了空内容"))
    return _library().store.add_annotation(
        owner,
        document_id,
        page=payload.page,
        quote=payload.quote,
        note=text,
        kind="ai_explain",
        block_index=payload.block_index,
        start_offset=payload.start_offset,
        end_offset=payload.end_offset,
        style="note",
    )


@router.get("/documents/{document_id}/annotations")
def list_annotations(
    document_id: str,
    user: AuthUser = Depends(get_current_user),
) -> Any:
    owner = _owner(user)
    try:
        _library().get_document(owner, document_id)
    except LibraryError as exc:
        return _error(exc)
    return {"items": _library().store.list_annotations(owner, document_id)}


@router.post("/documents/{document_id}/ask")
def ask_document(
    document_id: str,
    payload: DocumentQuestionRequest,
    user: AuthUser = Depends(get_current_user),
) -> Any:
    owner = _owner(user)
    try:
        blocks = _library().document_context(owner, document_id, payload.question)
    except LibraryError as exc:
        return _error(exc)

    if not blocks:
        return {
            "answer": "当前资料中没有找到能够支持该问题的内容。",
            "citations": [],
            "mode": "degraded",
            "warning_code": "no_match",
        }

    credentials = _ai_credentials(owner)
    if not credentials:
        return {
            "answer": "\n\n".join(block["text"] for block in blocks),
            "citations": blocks,
            "mode": "degraded",
            "warning": "未配置模型，当前只返回检索到的原文片段",
            "warning_code": "model_not_configured",
        }

    context = "\n\n".join(
        f"[来源 {index + 1}｜{block['citation']}]\n{block['text']}"
        for index, block in enumerate(blocks)
    )
    try:
        answer = _ai_chat(
            credentials,
            [
                {
                    "role": "system",
                    "content": "只能依据提供的资料回答。资料不足时明确说明。引用使用[来源 n]。",
                },
                {
                    "role": "user",
                    "content": f"问题：{payload.question}\n\n{context}",
                },
            ],
            max_tokens=1600,
        )
        return {
            "answer": answer.strip(),
            "citations": blocks,
            "mode": "live",
        }
    except Exception as exc:
        return {
            "answer": "\n\n".join(block["text"] for block in blocks),
            "citations": blocks,
            "mode": "degraded",
            "warning": f"模型调用失败，已返回检索原文：{exc}",
            "warning_code": "model_failed",
        }


LINK_PATTERN = re.compile(r"\[([^\]\n]{2,80})\]\((https?://[^\s)]+)\)")
BARE_URL_PATTERN = re.compile(r"(?<![\w(])(https?://[^\s)\]，。；、）]+)")
EXTERNAL_HEADINGS = ("教材之外", "资料之外", "补充说明", "外部资料", "参考来源")


def _extract_external_sources(answer: str) -> list[dict[str, str]]:
    """从模型回答里抽出可核验的外部来源（只认明确的链接，不做猜测）。"""
    found: list[dict[str, str]] = []
    seen: set[str] = set()

    for title, url in LINK_PATTERN.findall(answer):
        if url in seen:
            continue
        seen.add(url)
        found.append({"title": title.strip(), "url": url})

    for url in BARE_URL_PATTERN.findall(answer):
        cleaned = url.rstrip(".,;:）)")
        if cleaned in seen:
            continue
        seen.add(cleaned)
        found.append({"title": cleaned.split("//", 1)[-1][:60], "url": cleaned})

    return found[:8]


class QuestionRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


@router.post("/documents/{document_id}/qa")
def qa_document(
    document_id: str,
    payload: QuestionRequest,
    user: AuthUser = Depends(get_current_user),
) -> Any:
    """教材优先的知识问答：先查教材原文，再用模型补充并标注外部依据。"""
    owner = _owner(user)
    try:
        document = _library().get_document(owner, document_id)
        blocks = _library().document_context(owner, document_id, payload.question)
    except LibraryError as exc:
        return _error(exc)

    citations = [
        {
            "page": block.get("page"),
            "quote": block["text"][:1200],
            "citation": block["citation"],
        }
        for block in blocks
    ]

    if not blocks:
        return {
            "answer": "这本教材里没有检索到能回答这个问题的内容。可以换个问法，或者去教材里先翻到相关章节。",
            "mode": "empty",
            "citations": [],
            "external": [],
            "warning_code": "no_match",
        }

    credentials = _ai_credentials(owner)
    if not credentials:
        return {
            "answer": "\n\n".join(block["text"] for block in blocks),
            "mode": "degraded",
            "citations": citations,
            "external": [],
            "warning": "未配置模型，先把教材里检索到的原文返回给你",
            "warning_code": "model_not_configured",
        }

    context = "\n\n".join(
        f"[来源 {index + 1}｜{block['citation']}]\n{block['text']}"
        for index, block in enumerate(blocks)
    )
    system_prompt = (
        "你是课程助教，回答必须优先依据给定的教材片段。"
        "引用教材时在句末标注 [来源 n]。"
        "如果教材片段足以回答，就只讲教材内容，不要引入外部知识。"
        "如果教材不足以完整回答，先说明教材覆盖到哪一步，然后另起一节，"
        "标题固定为「## 教材之外的补充」，写通用知识，"
        "并为每条补充给出可核验来源，格式为 [来源标题](https://...)。"
        "不要编造 URL，找不到可靠来源就写「暂无可靠来源」。"
    )
    try:
        answer = _ai_chat(
            credentials,
            [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": f"教材：{document['filename']}\n\n问题：{payload.question}\n\n{context}",
                },
            ],
            max_tokens=1800,
        ).strip()
    except Exception as exc:
        return {
            "answer": "\n\n".join(block["text"] for block in blocks),
            "mode": "degraded",
            "citations": citations,
            "external": [],
            "warning": f"模型调用失败，已返回教材原文：{exc}",
            "warning_code": "model_failed",
        }

    external = _extract_external_sources(answer)
    supplemented = bool(external) or any(heading in answer for heading in EXTERNAL_HEADINGS)
    if supplemented:
        mode = "mixed"
    elif any(f"[来源 {index + 1}]" in answer for index in range(len(blocks))):
        mode = "grounded"
    else:
        mode = "live"

    return {
        "answer": answer,
        "mode": mode,
        "citations": citations,
        "external": external,
    }
