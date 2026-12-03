"""错题/老师题库 API。

路由前缀 ``/exam``；与 ``/learning`` 分域，但沿用同一 Token + RBAC。
文件上传使用 JSON + base64，避免本地环境额外安装 python-multipart。
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.deps import get_container
from app.exambank.analytics import compute_mastery, summarize_attempts
from app.exambank.errors import ExamBankError, ExamBankNotFoundError
from app.exambank.documents import document_to_pdf, render_pdf_pages
from app.exambank.exports import build_docx, build_pdf
from app.exambank.grouping import merge_page_continuations, prepare_drafts
from app.exambank.imports import ParsedImport, ParsedQuestion, parse_import, question_fingerprint
from app.exambank.matching import rank_candidates
from app.exambank.media import apply_media_classification
from app.exambank.solver import solve_and_review
from app.exambank.ocr import (
    _vision_credentials,
    analyze_question_images,
    classify_question_media,
    extract_image_questions,
    format_question_text,
)
from app.exambank.models import (
    AttemptCreate,
    ExportCreate,
    ImportCreate,
    ImportItemPatch,
    MatchRun,
    OcrBatchCreate,
    QuestionCreate,
    QuestionFormatUpdate,
    QuestionDraft,
    QuestionStatusUpdate,
    TagCreate,
    VisionImportCreate,
)

router = APIRouter(prefix="/exam", tags=["错题与题库"])


class SingleQuestionAnalyzeRequest(BaseModel):
    raw_text: str = Field(min_length=1, max_length=20000)
    allow_answer_analysis: bool = False


class BankCollectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=40)


class CommitImportRequest(BaseModel):
    collection_name: str = Field(default="", max_length=40)


def _owner(user: AuthUser) -> str:
    if user.role not in {"student", "teacher", "admin"}:
        raise ExamBankError(
            "题库仅学生、老师或管理员可用",
            code="exam_bank_forbidden",
            status_code=403,
        )
    return user.student_id or user.username


def _page_label(filename: str) -> str:
    match = re.search(r"(?:第\s*|page[-_ ]?)(\d{1,3})(?:\s*页)?", filename, re.IGNORECASE)
    return match.group(1) if match else ""


def _require_reviewer(user: AuthUser) -> None:
    if user.role not in {"teacher", "admin"}:
        raise ExamBankError(
            "仅管理员或老师可审核题目", code="exam_bank_forbidden", status_code=403
        )


def _decode(content_base64: str) -> bytes:
    raw = content_base64.strip()
    if "," in raw and raw.lower().startswith("data:"):
        raw = raw.split(",", 1)[1]
    try:
        return base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ExamBankError("文件内容不是合法 base64") from exc


def _normalize_answer(value: str) -> str:
    return re.sub(r"[\s，。；;、,.．:：()（）]+", "", str(value or "")).lower()


def _auto_correct(question: dict[str, Any], answer_text: str) -> bool:
    expected = _normalize_answer(question.get("reference_answer", ""))
    actual = _normalize_answer(answer_text)
    return bool(expected and actual and expected == actual)


def _all_questions(store: Any, owner: str) -> list[dict[str, Any]]:
    return store.list_questions(owner, limit=200)["items"]


def _refresh_mastery(store: Any, owner: str) -> list[dict[str, Any]]:
    events = store.list_attempts(owner, limit=2000)
    mastery = compute_mastery(_all_questions(store, owner), events)
    store.replace_mastery(owner, mastery)
    return mastery


def _question_or_404(store: Any, owner: str, question_id: str) -> dict[str, Any]:
    question = store.get_question(owner, question_id)
    if question is None:
        raise ExamBankNotFoundError("题目不存在")
    return question


def _ocr_error(exc: Exception) -> str:
    """把底层异常转成用户能理解、能行动的原因。"""

    text = str(exc).strip() or exc.__class__.__name__
    if "finish_reason=length" in text:
        return "模型思考过长，输出被截断；已关闭思考模式仍失败时请重试或拆分页面"
    if "超时" in text or "timed out" in text.lower():
        return "模型响应超时；这一页可能题目过多，请重试或拆分页面"
    if "429" in text or "rate limit" in text.lower():
        return "模型接口限流；稍后重试即可"
    if "JSON" in text or "json" in text:
        return "模型返回的题目格式不合法；重试通常会恢复"
    return text[:500]


def _run_ocr_job(
    job_id: str,
    owner: str,
    images: list[tuple[str, str]],
    *,
    concurrency: int = 3,
    max_tokens: int = 32768,
    timeout_seconds: int = 120,
) -> None:
    """后台并行识别页面；数据库写入留在主线程，避免 SQLite 争锁。

    每页一次视觉请求，并发数、单页额度和超时由页面设置传入。识别结果
    按原页序回填，这样第 1 页被切成多题时，也不会打乱第 2 页的题序。
    """

    store = get_container().exam_store
    learning = get_container().learning
    try:
        store.update_ocr_job(job_id, status="running")
        job = store.get_ocr_job(owner, job_id) or {}
        items = job.get("items") or []
        pairs = list(zip(items, images))
        completed = 0
        failed = 0
        drafts_by_index: dict[int, list[Any]] = {}
        for item, _ in pairs:
            store.update_ocr_item(item["id"], status="running")

        # 只把网络/视觉调用放进线程池；SQLite 更新全部回到主线程。
        workers = max(1, min(5, int(concurrency), len(pairs)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            future_pages = {
                pool.submit(
                    extract_image_questions,
                    learning,
                    owner,
                    image_base64,
                    max_tokens=max_tokens,
                    timeout_seconds=timeout_seconds,
                ): index
                for index, (_, (_, image_base64)) in enumerate(pairs)
            }
            for future in as_completed(future_pages):
                index = future_pages[future]
                item = pairs[index][0]
                try:
                    drafts = future.result()
                    if not drafts:
                        raise ExamBankError("这一页没有识别出题目")
                    drafts_by_index[index] = drafts
                    store.update_ocr_item(item["id"], status="succeeded")
                    completed += 1
                except Exception as exc:  # 单页失败保留原因，不拖垮整批
                    store.update_ocr_item(
                        item["id"], status="failed", error=_ocr_error(exc)
                    )
                    failed += 1
                store.update_ocr_job(
                    job_id, completed_count=completed, failed_count=failed
                )

        # 先按页做编号/空题/子题处理，再合并跨页续题。
        skipped = 0
        for index, (item, (filename, _image_base64)) in enumerate(pairs):
            drafts = drafts_by_index.get(index)
            if not drafts:
                continue
            before = len(drafts)
            prepared = prepare_drafts(
                drafts, source=filename, source_page=_page_label(filename)
            )
            skipped += max(0, before - len(prepared))
            drafts_by_index[index] = prepared
        drafts_by_index = merge_page_continuations(drafts_by_index)

        # 按原页序落草稿；额外题用锚点插入，保证跨页题序稳定。
        previous_item_id = ""
        for index, (item, (filename, _image_base64)) in enumerate(pairs):
            drafts = drafts_by_index.get(index)
            if not drafts:
                continue
            try:
                primary = drafts[0]
                store.update_ocr_item(
                    item["id"],
                    status="succeeded",
                    draft=primary.model_dump(),
                    fingerprint=question_fingerprint(primary),
                )
                previous_item_id = item["id"]
                for extra in drafts[1:]:
                    previous_item_id = store.add_ocr_item(
                        job_id,
                        filename,
                        draft=extra.model_dump(),
                        fingerprint=question_fingerprint(extra),
                        after_item_id=previous_item_id,
                    )
            except Exception as exc:
                store.update_ocr_item(
                    item["id"], status="failed", error=f"题目保存失败：{_ocr_error(exc)}"
                )
                completed = max(0, completed - 1)
                failed += 1
                store.update_ocr_job(
                    job_id, completed_count=completed, failed_count=failed
                )

        store.update_ocr_job(
            job_id,
            status="succeeded" if completed else "failed",
            error="；".join(
                part
                for part in (
                    "" if not failed else f"{failed} 页识别失败，原因见对应页；成功页仍可合并校对",
                    "" if not skipped else f"已自动跳过 {skipped} 道空白题",
                )
                if part
            ),
        )
    except Exception as exc:
        store.update_ocr_job(job_id, status="failed", error=f"任务执行失败：{_ocr_error(exc)}")


@router.get("/media", summary="读取题库附图")
def get_exam_media(
    path: str = Query(..., max_length=2000),
    user: AuthUser = Depends(get_current_user),
) -> FileResponse:
    """只允许读取当前用户 learning_images 目录下的图片，供预览缩略图使用。"""

    owner = _owner(user)
    root = (get_container().settings.learning_images_path / owner).resolve()
    target = Path(path).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ExamBankNotFoundError("图片不存在") from exc
    if not target.is_file() or target.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
        raise ExamBankNotFoundError("图片不存在")
    return FileResponse(target)


@router.get("/overview", summary="题库概览")
def overview(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    store = get_container().exam_store
    return {
        "stats": store.stats(owner),
        "recent_imports": store.list_import_batches(owner, limit=5),
    }


@router.get("/imports", summary="导入批次列表")
def list_imports(
    user: AuthUser = Depends(get_current_user),
    limit: int = Query(default=30, ge=1, le=100),
) -> dict[str, Any]:
    owner = _owner(user)
    return {"items": get_container().exam_store.list_import_batches(owner, limit)}


@router.post("/imports", summary="上传并预览导入文件")
def create_import(
    payload: ImportCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    content = _decode(payload.content_base64)
    suffix = payload.filename.rsplit(".", 1)[-1].lower() if "." in payload.filename else ""
    if payload.format == "image" or suffix in {"png", "jpg", "jpeg", "webp"}:
        if payload.format not in {None, "image"}:
            raise ExamBankError("图片导入不要同时指定其他格式")
        image_base64 = base64.b64encode(content).decode("ascii")
        drafts = prepare_drafts(
            extract_image_questions(
                get_container().learning,
                owner,
                image_base64,
                max_tokens=payload.max_tokens,
                timeout_seconds=payload.timeout_seconds,
            ),
            source=payload.filename,
        )
        if not drafts:
            raise ExamBankError("图片里没有识别出题目，请换一张更清晰的图片。")
        warning = "由 AI 自动切题，可能漏题/误切，请逐题校对；如有漏题请补录"
        parsed = ParsedImport(
            filename=payload.filename,
            format="image",
            items=[
                ParsedQuestion(
                    row_number=index,
                    draft=draft,
                    errors=[],
                    warnings=[warning],
                    fingerprint=question_fingerprint(draft),
                    raw={},
                )
                for index, draft in enumerate(drafts, start=1)
            ],
        )
    else:
        parsed = parse_import(
            payload.filename,
            content,
            format=payload.format,
            mapping=payload.mapping,
            media_dir=get_container().settings.learning_images_path / owner / "exam_docs",
        )
    batch = get_container().exam_store.create_import_batch(
        owner_id=owner,
        kind=payload.kind,
        filename=payload.filename,
        format=parsed.format,
        items=parsed.items,
        mapping=payload.mapping,
    )
    return {
        "batch": batch,
        "items": get_container().exam_store.list_import_items(owner, batch["id"]),
    }


@router.get("/imports/{batch_id}", summary="导入批次详情")
def get_import(
    batch_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    store = get_container().exam_store
    batch = store.get_import_batch(owner, batch_id)
    if batch is None:
        raise ExamBankNotFoundError("导入批次不存在")
    return {"batch": batch, "items": store.list_import_items(owner, batch_id)}


@router.patch("/imports/{batch_id}/items/{item_id}", summary="校对单行")
def patch_import_item(
    batch_id: str,
    item_id: str,
    payload: ImportItemPatch,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    patch = payload.model_dump(exclude_unset=True)
    item = get_container().exam_store.update_import_item(owner, batch_id, item_id, patch)
    return {"item": item}


@router.delete("/imports/{batch_id}/items/{item_id}", summary="删除预览中的误切行")
def delete_import_item(
    batch_id: str,
    item_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    batch = get_container().exam_store.delete_import_item(owner, batch_id, item_id)
    return {"deleted": True, "batch": batch}


@router.post("/imports/analyze-text", summary="AI 拆解单题文字")
def analyze_single_question_text(
    payload: SingleQuestionAnalyzeRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    learning = get_container().learning
    credentials = learning.credentials(owner)
    if credentials is None:
        raise ExamBankError("请先在账号与设置中配置可用的 AI 模型")
    prompt = (
        "你是大学试题结构识别器。把用户粘贴的整段文字拆成一道题，"
        "严格输出 JSON，不要 Markdown。字段：question_text, options(数组), "
        "reference_answer, analysis, knowledge_points(数组)。"
        "必须保留原题中的公式、符号、图表文字说明和题干语义，不得擅自改写题意。"
        "如果原文没有明确答案或解析，对应字段返回空字符串；"
        "如果无法可靠识别选项，options 返回空数组。"
        f"\n是否允许你推断答案解析：{'是' if payload.allow_answer_analysis else '否'}。"
    )
    try:
        raw = learning._chat(
            credentials,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": payload.raw_text},
            ],
            max_tokens=2400,
            timeout_seconds=90,
        ).strip()
    except Exception as exc:  # noqa: BLE001
        raise ExamBankError(f"题目分析失败：{exc}") from exc
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ExamBankError("模型没有返回可确认的题目结构，请重试或手动修改") from exc
    question_text = str(data.get("question_text") or "").strip()
    if not question_text:
        raise ExamBankError("模型未识别出题干，请补充文字后重试")
    options = [
        str(item).strip()
        for item in (data.get("options") or [])
        if str(item).strip()
    ][:20]
    knowledge = [
        str(item).strip()
        for item in (data.get("knowledge_points") or [])
        if str(item).strip()
    ][:12]
    return {
        "question_text": question_text[:12000],
        "options": options,
        "reference_answer": (
            str(data.get("reference_answer") or "").strip()[:12000]
            if payload.allow_answer_analysis
            else ""
        ),
        "analysis": (
            str(data.get("analysis") or "").strip()[:20000]
            if payload.allow_answer_analysis
            else ""
        ),
        "knowledge_points": knowledge,
        "mode": "ai",
        "needs_confirmation": True,
    }


@router.post("/imports/vision", summary="整页视觉识别 DOC/PDF")
def create_vision_import(
    payload: VisionImportCreate,
    background_tasks: BackgroundTasks,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    """把 DOC/DOCX/PDF 先渲染成页图，再交给视觉模型逐页切题。

    Word 转 PDF 和页面渲染是同步的；模型识别仍走后台 OCR job，避免
    一次请求卡几分钟。逐页识别比把零散 WMF 公式小图单独识别可靠。
    """
    owner = _owner(user)
    content = _decode(payload.content_base64)
    suffix = payload.filename.rsplit(".", 1)[-1].lower() if "." in payload.filename else ""
    fmt = str(payload.format or suffix).lower()
    if fmt not in {"pdf", "doc", "docx"}:
        raise ExamBankError("逐页识别只支持 PDF、DOC、DOCX")
    if len(content) > 30 * 1024 * 1024:
        raise ExamBankError("文件不能超过 30MB")
    learning = get_container().learning
    _vision_credentials(learning, owner, "做逐页识别")
    pdf_bytes = document_to_pdf(payload.filename, content)
    pages = render_pdf_pages(pdf_bytes, dpi=144, max_pages=30)
    if not pages:
        raise ExamBankError("文档没有可识别的页面")
    images = [
        (f"{Path(payload.filename).stem}-第{page}页.png", base64.b64encode(png).decode("ascii"))
        for page, png in pages
    ]
    store = get_container().exam_store
    job = store.create_ocr_job(
        owner_id=owner, kind=payload.kind, filenames=[name for name, _ in images]
    )
    background_tasks.add_task(
        _run_ocr_job,
        job["id"],
        owner,
        images,
        concurrency=payload.concurrency,
        max_tokens=payload.max_tokens,
        timeout_seconds=payload.timeout_seconds,
    )
    return {
        "job": store.get_ocr_job(owner, job["id"]),
        "settings": {
            "concurrency": payload.concurrency,
            "max_tokens": payload.max_tokens,
            "timeout_seconds": payload.timeout_seconds,
        },
        "page_count": len(images),
        "filename": payload.filename,
        "mode": "page_vision",
    }


@router.post("/imports/{batch_id}/items/{item_id}/ai-enrich", summary="AI 结合配图补答案")
def ai_enrich_import_item(
    batch_id: str,
    item_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    """只补空答案/空解析，避免覆盖老师已经校对过的内容。"""
    owner = _owner(user)
    store = get_container().exam_store
    item = store.get_import_item(owner, batch_id, item_id)
    if item is None:
        raise ExamBankNotFoundError("导入行不存在")
    payload = item.get("payload") or {}
    media = payload.get("media") or []
    if not media:
        raise ExamBankError("这道题没有配图，不需要图片分析。")
    result = analyze_question_images(
        get_container().learning,
        owner,
        str(payload.get("question_text") or ""),
        list(payload.get("options") or []),
        list(media),
    )
    patch: dict[str, Any] = {}
    current_answer = str(payload.get("reference_answer") or "").strip()
    if not current_answer or current_answer == "待确认":
        patch["reference_answer"] = result["reference_answer"]
    if not str(payload.get("analysis") or "").strip():
        analysis = result["analysis"]
        if result.get("figure_notes"):
            analysis = f"{analysis}\n\n图示说明：{result['figure_notes']}"
        patch["analysis"] = analysis
    if not payload.get("knowledge_points"):
        patch["knowledge_points"] = result["knowledge_points"]
    if not payload.get("difficulty") or payload.get("difficulty") == "medium":
        patch["difficulty"] = result["difficulty"]
    if not patch:
        return {"item": item, "message": "已有答案和解析，未覆盖。"}
    updated = store.update_import_item(owner, batch_id, item_id, patch)
    return {"item": updated, "figure_notes": result.get("figure_notes", "")}


@router.post(
    "/imports/{batch_id}/items/{item_id}/classify-media",
    summary="AI 区分题干公式与辅助图",
)
def classify_import_item_media(
    batch_id: str,
    item_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    """把题干里内嵌的公式图转成 LaTeX，几何/架构图移到题干下方。"""
    owner = _owner(user)
    store = get_container().exam_store
    item = store.get_import_item(owner, batch_id, item_id)
    if item is None:
        raise ExamBankNotFoundError("导入行不存在")
    payload = item.get("payload") or {}
    media = list(payload.get("media") or [])
    if not media:
        raise ExamBankError("这道题没有内嵌图片，不需要分析。")
    raw_text = str(payload.get("raw_text") or "")
    if not raw_text or not any(str(m.get("token") or "") for m in media if isinstance(m, dict)):
        raise ExamBankError("这道题是旧导入数据，缺少图片位置；请重新上传文档后再分析。")
    draft = QuestionDraft.model_validate(payload)
    classifications = classify_question_media(
        get_container().learning,
        owner,
        raw_text,
        list(payload.get("options") or []),
        media,
    )
    updated_draft = apply_media_classification(draft, classifications)
    patch = updated_draft.model_dump()
    answer_error = ""
    answer_filled = False
    needs_answer = not str(payload.get("reference_answer") or "").strip() or not str(
        payload.get("analysis") or ""
    ).strip()
    if needs_answer:
        # 分类后题干里的公式图已经被移走；用分类前的原图和原文补答案，
        # 这样纯公式题也能拿到参考答案。
        shown = raw_text
        for number, media_item in enumerate(media, start=1):
            token = str(media_item.get("token") or "")
            if token:
                shown = shown.replace(token, f"[图{number}]")
        try:
            result = analyze_question_images(
                get_container().learning,
                owner,
                shown,
                list(payload.get("options") or []),
                media,
            )
            if not str(payload.get("reference_answer") or "").strip():
                patch["reference_answer"] = result["reference_answer"]
                answer_filled = True
            if not str(payload.get("analysis") or "").strip():
                analysis = result["analysis"]
                if result.get("figure_notes"):
                    analysis = f"{analysis}\n\n图示说明：{result['figure_notes']}"
                patch["analysis"] = analysis
                answer_filled = True
            if not payload.get("knowledge_points"):
                patch["knowledge_points"] = result["knowledge_points"]
            if not payload.get("difficulty") or payload.get("difficulty") == "medium":
                patch["difficulty"] = result["difficulty"]
        except ExamBankError as exc:
            answer_error = str(exc)
    updated = store.update_import_item(owner, batch_id, item_id, patch)
    inline_count = sum(1 for item in classifications if item["role"] == "stem_inline")
    figure_count = sum(1 for item in classifications if item["role"] != "stem_inline")
    return {
        "item": updated,
        "classifications": classifications,
        "summary": {
            "inline": inline_count,
            "figures": figure_count,
            "answer_filled": answer_filled,
            "answer_error": answer_error,
        },
    }


@router.post(
    "/imports/{batch_id}/items/{item_id}/format-text",
    summary="AI 重排题干与答案的 LaTeX",
)
def format_import_item_text(
    batch_id: str,
    item_id: str,
    payload: QuestionFormatUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    """只修 LaTeX/转义并保存，不改变题目业务字段。"""
    owner = _owner(user)
    store = get_container().exam_store
    item = store.get_import_item(owner, batch_id, item_id)
    if item is None:
        raise ExamBankNotFoundError("导入行不存在")
    current = item.get("payload") or {}
    question = payload.question_text.strip() or str(current.get("question_text") or "")
    answer = payload.reference_answer.strip() or str(current.get("reference_answer") or "")
    result = format_question_text(get_container().learning, owner, question, answer)
    patch: dict[str, Any] = {"question_text": result["question_text"]}
    if result.get("reference_answer"):
        patch["reference_answer"] = result["reference_answer"]
    updated = store.update_import_item(owner, batch_id, item_id, patch)
    return {"item": updated, "mode": "ai"}


@router.post("/imports/{batch_id}/commit", summary="提交导入批次")
def commit_import(
    batch_id: str,
    payload: CommitImportRequest | None = None,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    status = "draft" if user.role == "teacher" else "published"
    return get_container().exam_store.commit_import_batch(
        owner,
        batch_id,
        status=status,
        collection_name=payload.collection_name if payload else "",
    )


@router.post("/ocr/jobs", summary="批量图片识别任务")
def create_ocr_job(
    payload: OcrBatchCreate,
    background_tasks: BackgroundTasks,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    """最多 10 张，先建持久任务再后台逐张识别；页面可离开后回来轮询。"""
    owner = _owner(user)
    images: list[tuple[str, str]] = []
    for image in payload.images:
        content = _decode(image.content_base64)
        if not content:
            raise ExamBankError("图片内容为空")
        if len(content) > 12 * 1024 * 1024:
            raise ExamBankError("单张图片不能超过 12MB")
        filename = image.filename.replace("\\", "/").rsplit("/", 1)[-1][:240] or "image"
        images.append((filename, base64.b64encode(content).decode("ascii")))
    store = get_container().exam_store
    job = store.create_ocr_job(
        owner_id=owner, kind=payload.kind, filenames=[name for name, _ in images]
    )
    background_tasks.add_task(
        _run_ocr_job,
        job["id"],
        owner,
        images,
        max_tokens=payload.max_tokens,
        timeout_seconds=payload.timeout_seconds,
    )
    return {"job": store.get_ocr_job(owner, job["id"])}


@router.get("/ocr/jobs", summary="批量图片识别任务列表")
def list_ocr_jobs(
    user: AuthUser = Depends(get_current_user),
    limit: int = Query(default=10, ge=1, le=30),
) -> dict[str, Any]:
    owner = _owner(user)
    return {"items": get_container().exam_store.list_ocr_jobs(owner, limit=limit)}


@router.get("/ocr/jobs/{job_id}", summary="批量图片识别任务详情")
def get_ocr_job(
    job_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    job = get_container().exam_store.get_ocr_job(owner, job_id)
    if job is None:
        raise ExamBankNotFoundError("识别任务不存在")
    return {"job": job}


@router.post("/ocr/jobs/{job_id}/apply", summary="把识别成功的图片合成导入批次")
def apply_ocr_job(
    job_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    store = get_container().exam_store
    job = store.get_ocr_job(owner, job_id)
    if job is None:
        raise ExamBankNotFoundError("识别任务不存在")
    if job.get("batch_id"):
        batch = store.get_import_batch(owner, job["batch_id"])
        return {"job": store.get_ocr_job(owner, job_id), "batch": batch}
    if job["status"] in {"queued", "running"}:
        raise ExamBankError("图片还在识别中，请稍后再合并", status_code=409)
    parsed: list[ParsedQuestion] = []
    for item in job.get("items") or []:
        if item.get("status") != "succeeded" or not item.get("draft"):
            continue
        draft = QuestionDraft.model_validate(item["draft"])
        parsed.append(
            ParsedQuestion(
                row_number=len(parsed) + 1,
                draft=draft,
                errors=[],
                warnings=["由 AI 自动切题，可能漏题/误切，请逐题校对；如有漏题请补录"],
                fingerprint=question_fingerprint(draft),
                raw={"filename": item.get("filename", "")},
            )
        )
    if not parsed:
        raise ExamBankError("没有识别成功的图片，无法生成导入草稿")
    batch = store.create_import_batch(
        owner_id=owner,
        kind=job["kind"],
        filename=f"批量图片-{job_id}",
        format="image",
        items=parsed,
    )
    store.update_ocr_job(job_id, batch_id=batch["id"])
    return {
        "job": store.get_ocr_job(owner, job_id),
        "batch": batch,
    }


@router.get("/bank/collections", summary="训练题库分组列表")
def list_bank_collections(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    return {"items": get_container().exam_store.list_bank_collections(owner)}


@router.post("/bank/collections", summary="新建训练题库分组")
def create_bank_collection(
    payload: BankCollectionCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    return get_container().exam_store.create_bank_collection(owner, payload.name)


@router.get("/bank/questions", summary="题库题目列表")
def list_questions(
    user: AuthUser = Depends(get_current_user),
    kind: str | None = Query(default=None, pattern="^(wrong|bank)$"),
    status: str | None = Query(default=None),
    q: str = Query(default="", max_length=120),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    owner = _owner(user)
    return get_container().exam_store.list_questions(
        owner, kind=kind, status=status, query=q, limit=limit, offset=offset
    )


@router.post("/bank/questions", summary="手工新增题库题目")
def create_question(
    payload: QuestionCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    draft = QuestionDraft.model_validate(payload.model_dump(exclude={"kind"}))
    status = "draft" if user.role == "teacher" else "published"
    question = get_container().exam_store.create_question(owner, payload.kind, draft, status=status)
    return {"question": question}


@router.get("/bank/questions/{question_id}", summary="题库题目详情")
def get_question(
    question_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    question = get_container().exam_store.get_question(owner, question_id)
    if question is None:
        raise ExamBankNotFoundError("题目不存在")
    return {"question": question}


@router.patch("/bank/questions/{question_id}", summary="修改题库题目")
def update_question(
    question_id: str,
    payload: QuestionDraft,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    question = get_container().exam_store.update_question(owner, question_id, payload)
    if question is None:
        raise ExamBankNotFoundError("题目不存在")
    get_container().audit.record("exam_question_update", "", question_id, {"title": payload.question_text[:80]})
    return {"question": question}


@router.delete("/bank/questions/{question_id}", summary="删除题目（移入七天回收站）")
def delete_question(
    question_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    question = get_container().exam_store.delete_question(owner, question_id)
    get_container().audit.record("exam_question_delete", "", question_id, {"title": (question or {}).get("question_text", "")[:80]})
    return {"deleted": True, "question": question}


@router.get("/trash", summary="题库回收站")
def list_trash(
    user: AuthUser = Depends(get_current_user),
    limit: int = Query(default=100, ge=1, le=200),
) -> dict[str, Any]:
    return get_container().exam_store.list_trash(_owner(user), limit)


@router.post("/trash/{question_id}/restore", summary="恢复回收站题目")
def restore_trash(
    question_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    question = get_container().exam_store.restore_question(owner, question_id)
    get_container().audit.record("exam_question_restore", "", question_id, {})
    return {"restored": True, "question": question}


@router.delete("/trash/{question_id}", summary="永久删除回收站题目")
def purge_trash(
    question_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    deleted = get_container().exam_store.purge_question(owner, question_id)
    if not deleted:
        raise ExamBankNotFoundError("回收站中没有这道题")
    get_container().audit.record("exam_question_purge", "", question_id, {})
    return {"deleted": True}


@router.get("/review/queue", summary="老师待审核题目")
def review_queue(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    _require_reviewer(user)
    return get_container().exam_store.review_queue(_owner(user))


@router.patch("/bank/questions/{question_id}/status", summary="审核题目状态（管理员/老师）")
def update_question_status(
    question_id: str,
    payload: QuestionStatusUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_reviewer(user)
    owner = _owner(user)
    store = get_container().exam_store
    question = store.update_question_status(
        owner,
        question_id,
        payload.status,
        reason=payload.reason,
        reviewed_by=user.username,
    )
    if question is None:
        raise ExamBankNotFoundError("题目不存在")
    get_container().audit.record(
        "exam_review",
        "",
        question_id,
        {"action": payload.status, "by": user.username, "reason": payload.reason},
    )
    return {"question": question}


@router.post("/review/{question_id}", summary="老师发布/撤回题目")
def review_question(
    question_id: str,
    payload: QuestionStatusUpdate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_reviewer(user)
    if payload.status not in {"published", "withdrawn"}:
        raise ExamBankError("审核动作只支持发布或撤回")
    owner = _owner(user)
    question = get_container().exam_store.update_question_status(
        owner,
        question_id,
        payload.status,
        reason=payload.reason,
        reviewed_by=user.username,
    )
    if question is None:
        raise ExamBankNotFoundError("题目不存在")
    get_container().audit.record(
        "exam_review",
        "",
        question_id,
        {"action": payload.status, "by": user.username, "reason": payload.reason},
    )
    return {"question": question}


@router.post("/attempts", summary="记录一次作答")
def create_attempt(
    payload: AttemptCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    store = get_container().exam_store
    question = _question_or_404(store, owner, payload.question_id)
    correct = payload.is_correct
    if correct is None:
        correct = _auto_correct(question, payload.answer_text)
    score = payload.score if payload.score is not None else (1.0 if correct else 0.0)
    event = store.create_attempt(
        owner_id=owner,
        question_id=payload.question_id,
        answer_text=payload.answer_text,
        is_correct=bool(correct),
        score=score,
        error_type=payload.error_type,
        source=payload.source,
        event_id=payload.event_id,
    )
    mastery = _refresh_mastery(store, owner)
    return {
        "event": event,
        "mastery": mastery,
        "summary": summarize_attempts(_all_questions(store, owner), store.list_attempts(owner, limit=2000)),
    }


@router.get("/attempts", summary="作答记录")
def list_attempts(
    user: AuthUser = Depends(get_current_user),
    question_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    owner = _owner(user)
    store = get_container().exam_store
    events = store.list_attempts(owner, question_id=question_id, limit=limit)
    questions = {item["id"]: item for item in _all_questions(store, owner)}
    for event in events:
        question = questions.get(event["question_id"], {})
        event["question_text"] = question.get("question_text", "")
        event["knowledge_points"] = question.get("knowledge_points", [])
    return {"items": events}


@router.get("/mastery", summary="知识点掌握度")
def get_mastery(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    store = get_container().exam_store
    return {"items": _refresh_mastery(store, owner), "algorithm_version": "v1"}


@router.get("/stats/error-types", summary="错因分布")
def error_type_stats(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    store = get_container().exam_store
    summary = summarize_attempts(
        _all_questions(store, owner), store.list_attempts(owner, limit=2000)
    )
    return {
        "items": summary["error_distribution"],
        "total_attempts": summary["total_attempts"],
        "accuracy": summary["accuracy"],
    }


@router.get("/study-state", summary="学情总览")
def study_state(user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    owner = _owner(user)
    store = get_container().exam_store
    summary = summarize_attempts(
        _all_questions(store, owner), store.list_attempts(owner, limit=2000)
    )
    summary["recent_attempts"] = store.list_attempts(owner, limit=8)
    return summary


@router.get("/review/due", summary="今日待复习")
def due_review(
    user: AuthUser = Depends(get_current_user),
    limit: int = Query(default=30, ge=1, le=100),
) -> dict[str, Any]:
    owner = _owner(user)
    return get_container().exam_store.list_due_questions(owner, limit=limit)


@router.post("/matches/run", summary="错题匹配老师题库")
def run_matches(
    payload: MatchRun,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    store = get_container().exam_store
    question = _question_or_404(store, owner, payload.question_id)
    candidates = store.list_questions(owner, kind="bank", limit=200)["items"]
    ranked = rank_candidates(question, candidates, limit=payload.limit)
    store.replace_matches(
        owner,
        payload.question_id,
        [
            {
                "bank_question_id": item["id"],
                "score": item["score"],
                "reasons": item["reasons"],
            }
            for item in ranked
        ],
    )
    return {
        "question_id": payload.question_id,
        "matches": [
            {
                "bank_question": item,
                "score": item["score"],
                "reasons": item["reasons"],
            }
            for item in ranked
        ],
    }


@router.get("/questions/{question_id}/matches", summary="错题匹配结果")
def get_matches(
    question_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    store = get_container().exam_store
    question = _question_or_404(store, owner, question_id)
    rows = store.list_matches(owner, question_id)
    if not rows:
        candidates = store.list_questions(owner, kind="bank", limit=200)["items"]
        ranked = rank_candidates(question, candidates, limit=5)
        store.replace_matches(
            owner,
            question_id,
            [
                {
                    "bank_question_id": item["id"],
                    "score": item["score"],
                    "reasons": item["reasons"],
                }
                for item in ranked
            ],
        )
        rows = store.list_matches(owner, question_id)
    by_id = {
        item["id"]: item
        for item in store.get_questions_by_ids(
            owner, [row["bank_question_id"] for row in rows]
        )
    }
    return {
        "question_id": question_id,
        "items": [
            {
                "bank_question": by_id.get(row["bank_question_id"]),
                "score": row["score"],
                "reasons": row["reasons"],
            }
            for row in rows
            if row["bank_question_id"] in by_id
        ],
    }


@router.get("/questions/{question_id}/similar", summary="相似题推荐")
def get_similar(
    question_id: str,
    user: AuthUser = Depends(get_current_user),
    limit: int = Query(default=5, ge=1, le=20),
) -> dict[str, Any]:
    owner = _owner(user)
    store = get_container().exam_store
    question = _question_or_404(store, owner, question_id)
    candidates = store.list_questions(owner, limit=200)["items"]
    ranked = rank_candidates(question, candidates, limit=limit, exclude_same_kind=False)
    return {
        "question_id": question_id,
        "items": [
            {"question": item, "score": item["score"], "reasons": item["reasons"]}
            for item in ranked
            if item["id"] != question_id
        ],
    }


def _needs_ai_answer(question: dict[str, Any]) -> bool:
    answer = str(question.get("reference_answer") or "").strip()
    analysis = str(question.get("analysis") or "").strip()
    return (
        not answer
        or answer in {"待确认", "无法确定", "（未填写）", "未填写"}
        or not analysis
    )


def _fill_export_answers(
    questions: list[dict[str, Any]], owner: str, store: Any
) -> list[dict[str, Any]]:
    """导出前补齐缺失答案；每道题都经过 solver + reviewer 两遍。"""
    missing = [(index, item) for index, item in enumerate(questions) if _needs_ai_answer(item)]
    if not missing:
        return questions
    learning = get_container().learning
    results: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {
            pool.submit(
                solve_and_review,
                learning,
                owner,
                str(item.get("question_text") or ""),
                item.get("options") or [],
                item.get("media") or [],
            ): (index, item)
            for index, item in missing
        }
        for future in as_completed(futures):
            index, item = futures[future]
            try:
                results[item["id"]] = future.result()
            except Exception as exc:  # noqa: BLE001 - aggregate per question
                errors.append(f"第 {index + 1} 题：{exc}")
    if errors:
        raise ExamBankError("AI 补全解答失败：" + "；".join(errors[:3]))
    for item in questions:
        result = results.get(item["id"])
        if not result:
            continue
        updated = store.update_question_answer(
            owner,
            item["id"],
            result["reference_answer"],
            result["analysis"],
        )
        if updated:
            item.update(updated)
    return questions


@router.post("/exports", summary="勾选题目导出 PDF/DOCX")
def create_export(
    payload: ExportCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    store = get_container().exam_store
    questions = store.get_questions_by_ids(owner, payload.question_ids)
    if not questions:
        raise ExamBankNotFoundError("没有可导出的题目")
    try:
        if payload.ai_answers and payload.include_answer:
            questions = _fill_export_answers(questions, owner, store)
        options = dict(
            include_answer=payload.include_answer,
            include_analysis=payload.include_analysis,
            include_meta=payload.include_meta,
            include_original=payload.include_original,
            original_position=payload.original_position,
        )
        content = (
            build_pdf(questions, payload.title, **options)
            if payload.format == "pdf"
            else build_docx(questions, payload.title, **options)
        )
    except Exception as exc:
        if isinstance(exc, ExamBankError):
            raise
        raise ExamBankError("导出生成失败") from exc
    filename = f"错题整理-{len(questions)}题.{payload.format}"
    return store.create_export(
        owner_id=owner,
        fmt=payload.format,
        filename=filename,
        content=content,
        question_count=len(questions),
    )


@router.get("/exports/{export_id}/download", summary="下载导出文件")
def download_export(
    export_id: str,
    user: AuthUser = Depends(get_current_user),
) -> FileResponse:
    owner = _owner(user)
    store = get_container().exam_store
    export = store.get_export(owner, export_id)
    if export is None:
        raise ExamBankNotFoundError("导出记录不存在")
    path = store.export_path(export_id, export["format"])
    if not path.exists():
        raise ExamBankNotFoundError("导出文件已删除，请重新导出")
    media = "application/pdf" if export["format"] == "pdf" else (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    return FileResponse(path, media_type=media, filename=export["filename"])


@router.get("/tags", summary="标签列表")
def list_tags(
    user: AuthUser = Depends(get_current_user),
    tag_type: str | None = Query(default=None),
) -> dict[str, Any]:
    owner = _owner(user)
    if tag_type == "bank_collection":
        return {"items": get_container().exam_store.list_bank_collections(owner)}
    return {"items": get_container().exam_store.list_tags(owner, tag_type)}


@router.post("/tags", summary="新建标签")
def create_tag(
    payload: TagCreate,
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    owner = _owner(user)
    return {"tag": get_container().exam_store.create_tag(owner, payload.tag_type, payload.name)}
