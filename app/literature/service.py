"""Literature research use cases and the read-only project evidence adapter."""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import mimetypes
import re
import shutil
import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any

from app.literature.catalog import get_paper
from app.literature.ai import (
    ANALYSIS_PROMPT_VERSION,
    DETAILED_EXPERIMENT_FIELDS,
    DETAILED_METHOD_FIELDS,
    PAPER_ANALYSIS_DIMENSIONS,
    VISION_PROMPT_VERSION,
    LiteratureAI,
)
from app.literature.documents import (
    build_local_analysis,
    build_document_quality_report,
    classify_document_images,
    extract_local_paper,
    merge_ocr_region_into_page,
    ocr_health,
    ocr_pdf_region,
    recognize_image_text,
)
from app.literature.errors import (
    LiteratureAnnotationNotFoundError,
    LiteratureError,
    LiteratureAIConfigurationError,
    LiteratureInputError,
    LiteraturePaperNotFoundError,
    LiteratureTranslationJobConflictError,
    LiteratureTranslationJobNotFoundError,
)
from app.literature.external import ExternalLiteratureClient
from app.literature.pdf_render import render_pdf_page
from app.literature.store import LiteratureStore
from app.literature.translation import (
    TRANSLATION_MAX_ACTIVE_JOBS,
    TRANSLATION_MAX_ACTIVE_JOBS_PER_OWNER,
    TRANSLATION_POLL_RECOMMENDED_MS,
    TranslationTaskManager,
)


def _owner_id(owner_id: str) -> str:
    value = owner_id.strip()
    if not value:
        raise LiteratureInputError("无法识别当前匿名体验用户")
    return value


def _tokens(value: str) -> set[str]:
    return {
        token.casefold()
        for token in re.findall(
            r"[A-Za-z][A-Za-z0-9_-]{2,}|[\u4e00-\u9fff]{2,}",
            value or "",
        )
    }


def _clean_tags(values: list[str] | tuple[str, ...] | None) -> list[str]:
    return list(
        dict.fromkeys(
            value.strip()
            for value in (values or [])
            if isinstance(value, str) and value.strip()
        )
    )[:12]


HIGHLIGHT_COLORS = frozenset({"yellow", "green", "blue", "pink"})
PDF_HIGHLIGHT_COLORS = frozenset(
    {"yellow", "green", "blue", "pink", "orange"}
)
PDF_MARKER_COLORS = frozenset({"red", "blue", "black", "green"})


def _citation_value(value: Any) -> str:
    return (
        " ".join(str(value or "").split())
        .replace("\\", "\\\\")
        .replace("{", "\\{")
        .replace("}", "\\}")
    )


def _analysis_detail_views(
    dimensions: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    method_labels = dict(DETAILED_METHOD_FIELDS)
    experiment_labels = dict(DETAILED_EXPERIMENT_FIELDS)
    method_fields: dict[str, dict[str, Any]] = {}
    modules: list[dict[str, Any]] = []
    equations: list[dict[str, Any]] = []
    for dimension_key in ("methods", "algorithms_models"):
        details = dimensions.get(dimension_key, {}).get("details")
        if not isinstance(details, dict):
            continue
        for field_key, value in (details.get("fields") or {}).items():
            if not isinstance(value, dict) or not value.get("claim"):
                continue
            candidate = {
                **value,
                "label": method_labels.get(field_key, field_key),
                "dimension": dimension_key,
            }
            current = method_fields.get(field_key)
            if current is None or len(candidate.get("evidence", [])) > len(
                current.get("evidence", [])
            ):
                method_fields[field_key] = candidate
        modules.extend(
            item
            for item in details.get("modules", [])
            if isinstance(item, dict)
        )
        equations.extend(
            item
            for item in details.get("equations", [])
            if isinstance(item, dict)
        )
    fallback_dimensions = {
        "research_problem": "research_questions",
        "existing_gap": "gaps",
        "proposed_method": "methods",
        "comparison": "innovations",
        "limitations": "limitations",
    }
    for field_key, dimension_key in fallback_dimensions.items():
        if field_key in method_fields:
            continue
        dimension = dimensions.get(dimension_key, {})
        if (
            dimension.get("status") != "reported"
            or not dimension.get("summary")
            or not dimension.get("evidence")
        ):
            continue
        method_fields[field_key] = {
            "statement_type": dimension.get(
                "statement_type",
                "model_inference",
            ),
            "claim": str(dimension["summary"]),
            "evidence": dimension.get("evidence", []),
            "label": method_labels.get(field_key, field_key),
            "dimension": dimension_key,
        }
    method_overview = {
        "status": "reported" if method_fields or modules or equations else "not_reported",
        "fields": [
            method_fields[key]
            for key, _label in DETAILED_METHOD_FIELDS
            if key in method_fields
        ],
        "modules": modules[:30],
        "equations": equations[:20],
    }

    experiment_fields: list[dict[str, Any]] = []
    seen_claims: set[tuple[str, str]] = set()
    for dimension_key in (
        "experimental_design",
        "data_sources",
        "baselines",
        "metrics",
        "results",
        "ablations",
    ):
        details = dimensions.get(dimension_key, {}).get("details")
        if not isinstance(details, dict):
            continue
        for field_key, value in (details.get("fields") or {}).items():
            if not isinstance(value, dict):
                continue
            for claim in value.get("claims", []):
                if not isinstance(claim, dict):
                    continue
                text = str(claim.get("claim", "")).strip()
                marker = (field_key, text)
                if not text or marker in seen_claims:
                    continue
                seen_claims.add(marker)
                experiment_fields.append(
                    {
                        **claim,
                        "field": field_key,
                        "label": experiment_labels.get(field_key, field_key),
                        "dimension": dimension_key,
                    }
                )
    experiment_fallbacks = {
        "datasets": "data_sources",
        "baselines": "baselines",
        "metrics": "metrics",
        "results": "results",
        "ablations": "ablations",
    }
    existing_fields = {
        str(item.get("field"))
        for item in experiment_fields
        if item.get("field")
    }
    for field_key, dimension_key in experiment_fallbacks.items():
        if field_key in existing_fields:
            continue
        dimension = dimensions.get(dimension_key, {})
        if (
            dimension.get("status") != "reported"
            or not dimension.get("summary")
            or not dimension.get("evidence")
        ):
            continue
        experiment_fields.append(
            {
                "statement_type": dimension.get(
                    "statement_type",
                    "model_inference",
                ),
                "claim": str(dimension["summary"]),
                "evidence": dimension.get("evidence", []),
                "field": field_key,
                "label": experiment_labels.get(field_key, field_key),
                "dimension": dimension_key,
            }
        )
    experiment_analysis = {
        "status": "reported" if experiment_fields else "not_reported",
        "fields": experiment_fields,
    }
    return method_overview, experiment_analysis


class LiteratureService:
    def __init__(
        self,
        store: LiteratureStore,
        ai: LiteratureAI | None = None,
        external: ExternalLiteratureClient | None = None,
    ) -> None:
        self.store = store
        self.ai = ai or LiteratureAI(None)
        self.external = external or ExternalLiteratureClient()
        self.translation_manager = TranslationTaskManager(self.store, self.ai)
        self.translation_manager.recover()
        self.store.prune_image_vision_cache()
        self._image_analysis_futures: dict[tuple[str, str], Future] = {}
        self._image_analysis_lock = threading.RLock()
        self._image_analysis_executor = ThreadPoolExecutor(
            max_workers=2,
            thread_name_prefix="literature-image-vision",
        )

    def reconfigure_ai(self, ai: LiteratureAI) -> None:
        self.translation_manager.replace_ai(ai)
        self.ai = ai

    def capabilities(self) -> dict[str, Any]:
        mock_ai = self.ai.provider_name.startswith("virtual-preview")
        ai_status = (
            "mock"
            if mock_ai
            else "available"
            if self.ai.is_configured
            else "not_configured"
        )
        vision_status = (
            "mock"
            if mock_ai
            else "available"
            if self.ai.is_vision_configured
            else "not_configured"
        )
        ocr = ocr_health()
        ai_message = (
            "当前为确定性模拟 AI，仅验证交互、任务和证据契约，不代表真实模型质量。"
            if mock_ai
            else "AI 仅在翻译、划选查词或生成相关文献建议时调用。"
            if self.ai.is_configured
            else "AI 翻译与查词未配置；收藏、笔记和证据表仍可使用。"
        )
        return {
            "runtime": {
                "ai_mode": "mock" if mock_ai else "real" if self.ai.is_configured else "not_configured",
                "vision_mode": "mock" if mock_ai else "real" if self.ai.is_vision_configured else "not_configured",
                "text_model": self.ai.model_name,
                "vision_model": self.ai.vision_model_name,
                "ocr": ocr,
                "real_quality_verified": False,
            },
            "search": {
                "status": "available",
                "message": "静态目录和本地导入论文均可检索；外部数据库尚未接入。",
            },
            "external_sources": {
                "status": "available_public_api",
                "providers": ["openalex", "crossref"],
                "message": (
                    "可经 OpenAlex 或 Crossref 官方公开 API 检索元数据；"
                    "网络失败时自动建议改用本地全文检索。"
                ),
            },
            "ai_assistant": {
                "status": ai_status,
                "message": ai_message,
            },
            "full_text_translation": {
                "status": ai_status,
                "message": (
                    "支持用户主动选择后分段翻译已核对的论文全文。"
                    if self.ai.is_configured
                    else "模型未配置，不会自动翻译或伪造全文。"
                ),
            },
            "context_word_lookup": {
                "status": ai_status,
                "message": (
                    "划选生词后结合前后文返回排序后的义项候选。"
                    if self.ai.is_configured
                    else "模型未配置，划选查词暂不可用。"
                ),
            },
            "local_paper_import": {
                "status": "available",
                "message": "支持 PDF、DOCX、TXT、Markdown、HTML 和 TeX 本地论文。",
            },
            "layout_aware_reader": {
                "status": "available",
                "message": "保留页码、坐标、阅读顺序、表格、公式和原位图片。",
            },
            "paper_analysis": {
                "status": ai_status,
                "message": (
                    "按 15 个研究维度提取结论，并逐条校验原文证据。"
                    if self.ai.is_configured
                    else "模型未配置，不会生成或补造论文总结。"
                ),
            },
            "visual_figure_analysis": {
                "status": vision_status,
                "message": (
                    "按图片哈希缓存、队列执行，结果始终关联原始图片。"
                    if self.ai.is_vision_configured and not mock_ai
                    else "当前视觉分析为模拟模式，不会写入真实视觉缓存。"
                    if mock_ai
                    else "模型未配置，图片仍可原位阅读但不会生成视觉描述。"
                ),
            },
            "pdf_ocr": {
                "status": ocr["status"],
                "engine": ocr["preferred_engine"],
                "health": ocr,
                "message": (
                    "OCR 引擎已安装；仍需运行真实扫描页验收。"
                    if ocr["status"] != "OCR_UNAVAILABLE"
                    else "未找到可用 OCR 引擎，扫描页会明确标记为待识别。"
                ),
            },
            "related_papers": {
                "status": "available",
                "message": (
                    "AI 仅在已核验目录和本地论文候选内排序，不会新增虚构文献。"
                    if self.ai.is_configured
                    else "使用本地主题与方法相似度推荐已存在的论文。"
                ),
            },
            "screening": {
                "status": "available",
                "message": "支持待筛选、纳入、排除和待全文四种状态。",
            },
            "collections": {
                "status": "available",
                "message": "支持自定义文献集合，不改变论文唯一来源。",
            },
            "csl_json": {
                "status": "available",
                "message": "支持 Zotero/CSL JSON 元数据批量导入和导出。",
            },
        }

    def bootstrap(self, owner_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        self.store.initialize_owner(owner_id)
        items = self.search(owner_id, q="")
        notes = self.store.list_notes(owner_id)
        saved = [item for item in items["items"] if item["saved"]]
        local_items = [item for item in items["items"] if item.get("is_local")]
        return {
            "status": "ok",
            "items": items["items"],
            "saved": saved,
            "saved_count": len(saved),
            "local_paper_count": len(local_items),
            "notes": notes,
            "collections": self.store.list_collections(owner_id),
            "screening": self.screening_summary(owner_id),
            "capabilities": self.capabilities(),
        }

    def data_health(self, owner_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        self.store.initialize_owner(owner_id)
        health = self.store.data_health(owner_id)
        health["portability"] = {
            "status": "available",
            "formats": [
                "workspace-json",
                "csl-json",
                "bibtex",
                "ris",
            ],
            "message": (
                "完整工作区快照包含正文、笔记、高亮、译文、"
                "翻译任务和文档资源。"
            ),
        }
        return health

    def export_workspace(self, owner_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        self.store.initialize_owner(owner_id)
        payload = self.store.export_workspace(owner_id)
        payload["manifest"]["message"] = (
            "完整工作区已导出；快照不含账号凭据或 API Key。"
        )
        return payload

    def _all_papers(
        self,
        owner_id: str,
        *,
        include_full_text: bool = False,
    ) -> list[dict[str, Any]]:
        self.store.initialize_owner(owner_id)
        saved_ids = {
            row["paper_id"] for row in self.store.list_saved(owner_id)
        }
        items: list[dict[str, Any]] = []
        for paper in self.store.list_local_papers(
            owner_id,
            include_full_text=include_full_text,
        ):
            paper["saved"] = paper["paper_id"] in saved_ids
            items.append(paper)
        return items

    def _find_paper(
        self,
        owner_id: str,
        paper_id: str,
        *,
        include_full_text: bool = False,
    ) -> dict[str, Any] | None:
        local = next(
            (
                paper
                for paper in self._all_papers(
                    owner_id,
                    include_full_text=include_full_text,
                )
                if paper["paper_id"] == paper_id
            ),
            None,
        )
        if local is not None:
            return local
        legacy = get_paper(paper_id)
        if legacy is not None:
            legacy.update(
                {
                    "source_url": legacy.get("url"),
                    "saved": self.store.is_saved(owner_id, paper_id),
                    "is_local": False,
                    "has_full_text": False,
                }
            )
        return legacy

    def search(
        self,
        owner_id: str,
        q: str,
        *,
        year: int | None = None,
        tag: str | None = None,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        needle = q.strip().casefold()
        normalized_tag = tag.strip().casefold() if tag else ""
        notes = self.store.list_notes(owner_id)
        note_counts: dict[str, int] = {}
        for note in notes:
            note_counts[note["paper_id"]] = note_counts.get(note["paper_id"], 0) + 1

        items: list[dict[str, Any]] = []
        for paper in self._all_papers(
            owner_id,
            include_full_text=bool(needle),
        ):
            if year is not None and paper.get("year") != year:
                continue
            if normalized_tag and normalized_tag not in {
                value.casefold() for value in paper["tags"]
            }:
                continue
            haystack = " ".join(
                [
                    paper["title"],
                    paper.get("abstract", ""),
                    paper.get("venue", ""),
                    paper.get("domain", ""),
                    paper.get("extension", ""),
                    paper.get("full_text", ""),
                    *paper["authors"],
                    *paper["tags"],
                ]
            ).casefold()
            if needle and needle not in haystack:
                continue
            item = deepcopy(paper)
            item["note_count"] = note_counts.get(paper["paper_id"], 0)
            if needle:
                full_text = str(paper.get("full_text", ""))
                lower_text = full_text.casefold()
                match_at = lower_text.find(needle)
                if match_at >= 0:
                    start = max(0, match_at - 100)
                    end = min(len(full_text), match_at + len(q.strip()) + 220)
                    item["match_excerpt"] = full_text[start:end].strip()
            item.pop("full_text", None)
            items.append(item)

        filters = []
        if needle:
            filters.append(f"关键词“{q.strip()}”")
        if year is not None:
            filters.append(f"年份 {year}")
        if tag:
            filters.append(f"标签“{tag.strip()}”")
        filter_text = "、".join(filters) or "当前条件"
        if items:
            status = "ok"
            message = f"找到 {len(items)} 篇文献。"
        else:
            status = "empty"
            message = f"{filter_text}下没有匹配文献，可清除筛选后重试。"
        return {
            "status": status,
            "message": message,
            "query": q,
            "filters": {"year": year, "tag": tag},
            "items": items,
            "result_count": len(items),
            "source": {
                "kind": "user_library",
                "status": "available",
                "message": "检索只包含当前用户导入或收藏的论文。",
            },
        }

    def search_external(
        self,
        owner_id: str,
        *,
        provider: str,
        q: str,
        limit: int = 20,
        year: int | None = None,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        result = self.external.search(
            provider=provider,
            query=q,
            limit=limit,
            year=year,
        )
        stored_external = {
            paper.get("external_id"): paper
            for paper in self.store.list_local_papers(
                owner_id,
                include_full_text=False,
            )
            if paper.get("is_external") and paper.get("external_id")
        }
        for item in result["items"]:
            stored = stored_external.get(item["external_id"])
            if stored is not None:
                item["saved"] = True
                item["stored_paper_id"] = stored["paper_id"]
        return result

    def save_external_paper(
        self,
        owner_id: str,
        paper: dict[str, Any],
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        provider = str(paper.get("provider", "")).strip().casefold()
        if provider not in {"openalex", "crossref"}:
            raise LiteratureInputError("不支持的外部论文来源")
        external_id = str(paper.get("external_id", "")).strip()
        title = str(paper.get("title", "")).strip()
        source_url = str(
            paper.get("source_url") or paper.get("url") or ""
        ).strip()
        if not external_id or not title:
            raise LiteratureInputError("外部论文缺少唯一标识或标题")
        if not re.match(r"^https?://", source_url, flags=re.IGNORECASE):
            raise LiteratureInputError("外部论文缺少可核验的 https 来源")
        content_hash = hashlib.sha256(
            f"{provider}:{external_id}".encode("utf-8")
        ).hexdigest()
        tags = _clean_tags(paper.get("tags"))
        stored = self.store.create_local_paper(
            owner_id,
            {
                "title": title[:300],
                "authors": [
                    str(author).strip()
                    for author in paper.get("authors", [])
                    if str(author).strip()
                ][:30],
                "year": paper.get("year"),
                "venue": str(paper.get("venue", "")).strip()[:200],
                "citations": int(paper.get("citations") or 0),
                "abstract": str(paper.get("abstract", ""))[:8000],
                "tags": tags,
                "method": str(paper.get("method", ""))[:4000],
                "evidence": str(paper.get("evidence", ""))[:4000],
                "limitation": str(paper.get("limitation", ""))[:4000],
                "domain": str(paper.get("domain", "")).strip()[:300],
                "extension": str(
                    paper.get("extension")
                    or "外部索引元数据，需阅读来源后补充研究延伸。"
                )[:500],
                "full_text": "",
                "page_count": 1,
                "file_name": external_id[:260],
                "file_type": "external",
                "file_size": 0,
                "source_url": source_url,
                "source_status": "external_index",
                "source_note": (
                    f"{provider.title()} 官方公开 API 元数据；"
                    "未下载或复制受限全文。"
                ),
                "content_sha256": content_hash,
                "doi": str(paper.get("doi", "")).strip(),
            },
        )
        duplicate = bool(stored.pop("duplicate", False))
        stored["saved"] = True
        stored["note_count"] = len(
            self.store.list_notes(owner_id, paper_id=stored["paper_id"])
        )
        return {
            "status": "duplicate" if duplicate else "saved",
            "duplicate": duplicate,
            "message": (
                "这篇外部论文已在文献库中。"
                if duplicate
                else "外部论文元数据已加入文献库。"
            ),
            "paper": stored,
        }

    def paper(self, owner_id: str, paper_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        paper = self._find_paper(owner_id, paper_id, include_full_text=True)
        if paper is None:
            raise LiteraturePaperNotFoundError()
        paper["notes"] = self.store.list_notes(owner_id, paper_id=paper_id)
        paper["highlights"] = self.store.list_highlights(owner_id, paper_id)
        paper["reading_progress"] = self.store.get_reading_progress(
            owner_id,
            paper_id,
        )
        paper["pdf_annotation_count"] = len(
            self.store.list_pdf_annotations(owner_id, paper_id)
        )
        document = self.store.get_document(owner_id, paper_id)
        paper["document_available"] = document is not None
        if document is not None:
            paper["document"] = {
                "parser": document["layout"].get("parser"),
                "page_count": document["layout"].get("page_count"),
                "ocr": document["layout"].get("ocr", {}),
                "warnings": document["layout"].get("warnings", []),
            }
        paper["page_render_available"] = bool(
            document is not None
            and str(paper.get("file_type") or "").casefold() == "pdf"
            and (
                any(
                    asset.get("kind") == "page"
                    for asset in document.get("assets", {}).values()
                )
                or shutil.which("powershell.exe") is not None
            )
        )
        paper["rendered_page_count"] = (
            int(paper.get("page_count") or 1)
            if paper["page_render_available"]
            else 0
        )
        return paper

    def toggle_saved(self, owner_id: str, paper_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        saved, updated_at = self.store.toggle_saved(owner_id, paper_id)
        self.store.initialize_owner(owner_id)
        saved_rows = self.store.list_saved(owner_id)
        return {
            "paper_id": paper_id,
            "saved": saved,
            "saved_count": len(saved_rows),
            "updated_at": updated_at,
            "message": "已加入文献库。" if saved else "已从文献库移除。",
        }

    def remove_saved(self, owner_id: str, paper_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        result = self.store.remove_saved(owner_id, paper_id)
        result["saved_count"] = len(self.store.list_saved(owner_id))
        result["message"] = "已从文献库移除。" if result["removed"] else "论文不在文献库中。"
        return result

    def saved(self, owner_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        item_map = {
            paper["paper_id"]: paper
            for paper in self._all_papers(owner_id)
        }
        notes = self.store.list_notes(owner_id)
        note_counts: dict[str, int] = {}
        for note in notes:
            note_counts[note["paper_id"]] = note_counts.get(note["paper_id"], 0) + 1
        items = []
        for saved in self.store.list_saved(owner_id):
            source = item_map.get(saved["paper_id"])
            if source is None:
                source = get_paper(saved["paper_id"])
            if source is None:
                continue
            paper = deepcopy(source)
            paper.setdefault("source_url", paper.get("url", ""))
            paper.setdefault("is_local", False)
            paper.setdefault("has_full_text", False)
            paper.update(
                {
                    "saved": True,
                    "saved_at": saved["created_at"],
                    "note_count": note_counts.get(paper["paper_id"], 0),
                }
            )
            items.append(paper)
        return {"items": items, "count": len(items)}

    def add_note(
        self,
        owner_id: str,
        *,
        paper_id: str,
        content: str,
        section: str,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        return self.store.add_note(
            owner_id,
            paper_id=paper_id,
            section=section,
            content=content,
        )

    def notes(self, owner_id: str, *, paper_id: str | None = None) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        self.store.initialize_owner(owner_id)
        if paper_id is not None and self._find_paper(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        items = self.store.list_notes(owner_id, paper_id=paper_id)
        return {"items": items, "count": len(items), "paper_id": paper_id}

    def delete_note(self, owner_id: str, note_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        self.store.delete_note(owner_id, note_id)
        return {"note_id": note_id, "deleted": True}

    def add_highlight(
        self,
        owner_id: str,
        *,
        paper_id: str,
        quote: str,
        start_offset: int | None,
        end_offset: int | None,
        color: str,
        note: str,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        paper = self._find_paper(owner_id, paper_id, include_full_text=True)
        if paper is None:
            raise LiteraturePaperNotFoundError()
        clean_quote = quote.strip()
        if not clean_quote:
            raise LiteratureInputError("高亮原文不能为空")
        if len(clean_quote) > 2000:
            raise LiteratureInputError("单条高亮最多 2,000 个字符")
        if color not in HIGHLIGHT_COLORS:
            raise LiteratureInputError("高亮颜色不支持")
        clean_note = note.strip()
        if len(clean_note) > 2000:
            raise LiteratureInputError("高亮批注最多 2,000 个字符")
        source_text = str(paper.get("full_text") or paper.get("abstract") or "")
        if start_offset is None or end_offset is None:
            found_at = source_text.find(clean_quote)
            start_offset = found_at if found_at >= 0 else None
            end_offset = (
                found_at + len(clean_quote)
                if found_at >= 0
                else None
            )
        if (
            start_offset is not None
            and end_offset is not None
            and (
                start_offset < 0
                or end_offset <= start_offset
                or end_offset > len(source_text)
            )
        ):
            start_offset = None
            end_offset = None
        return self.store.add_highlight(
            owner_id,
            paper_id=paper_id,
            quote=clean_quote,
            start_offset=start_offset,
            end_offset=end_offset,
            color=color,
            note=clean_note,
        )

    def highlights(self, owner_id: str, paper_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        if self._find_paper(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        items = self.store.list_highlights(owner_id, paper_id)
        return {"paper_id": paper_id, "items": items, "count": len(items)}

    def update_highlight(
        self,
        owner_id: str,
        highlight_id: str,
        *,
        color: str | None,
        note: str | None,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        if color is not None and color not in HIGHLIGHT_COLORS:
            raise LiteratureInputError("高亮颜色不支持")
        if note is not None and len(note.strip()) > 2000:
            raise LiteratureInputError("高亮批注最多 2,000 个字符")
        return self.store.update_highlight(
            owner_id,
            highlight_id,
            color=color,
            note=note.strip() if note is not None else None,
        )

    def delete_highlight(self, owner_id: str, highlight_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        self.store.delete_highlight(owner_id, highlight_id)
        return {"highlight_id": highlight_id, "deleted": True}

    @staticmethod
    def _annotation_number(
        value: Any,
        *,
        name: str,
        maximum: float = 1.0,
    ) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise LiteratureInputError(f"{name}坐标无效") from exc
        if not 0 <= number <= maximum:
            raise LiteratureInputError(f"{name}坐标超出页面范围")
        return round(number, 5)

    def _pdf_annotation_context(
        self,
        owner_id: str,
        paper_id: str,
    ) -> tuple[dict[str, Any], dict[str, Any], str, int]:
        paper = self._find_paper(owner_id, paper_id)
        if paper is None:
            raise LiteraturePaperNotFoundError()
        document = self.store.get_document(owner_id, paper_id)
        if (
            document is None
            or str(paper.get("file_type") or "").casefold() != "pdf"
        ):
            raise LiteratureInputError("只有保留原始文件的 PDF 支持页面批注")
        page_count = max(
            1,
            int(
                document.get("layout", {}).get("page_count")
                or paper.get("page_count")
                or 1
            ),
        )
        source_sha256 = str(paper.get("content_sha256") or "")
        if not source_sha256:
            path, _mime, _filename = self.document_file(
                owner_id,
                paper_id,
            )
            source_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        return paper, document, source_sha256, page_count

    def create_pdf_annotation(
        self,
        owner_id: str,
        paper_id: str,
        *,
        annotation_type: str,
        page_number: int,
        color: str,
        stroke_width: float,
        rects: list[dict[str, Any]],
        path: list[dict[str, Any]],
        selected_text: str = "",
        annotation_id: str | None = None,
        coordinate_space: str = "pdf_page",
        anchor: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        paper, _document, source_sha256, page_count = (
            self._pdf_annotation_context(owner_id, paper_id)
        )
        if not 1 <= int(page_number) <= page_count:
            raise LiteratureInputError("批注页码超出论文页数")
        if coordinate_space not in {"pdf_page", "continuous_flow"}:
            raise LiteratureInputError("批注坐标空间不支持")
        anchor = anchor if isinstance(anchor, dict) else {}
        if len(json.dumps(anchor, ensure_ascii=False)) > 20_000:
            raise LiteratureInputError("批注文字锚点过大")
        if annotation_type == "highlight":
            if color not in PDF_HIGHLIGHT_COLORS:
                raise LiteratureInputError("荧光笔颜色不支持")
            if not rects:
                raise LiteratureInputError("荧光笔缺少文字选区坐标")
        elif annotation_type == "marker":
            if color not in PDF_MARKER_COLORS:
                raise LiteratureInputError("记号笔颜色不支持")
            if len(path) < 2:
                raise LiteratureInputError("记号笔笔迹至少需要两个点")
        else:
            raise LiteratureInputError("不支持的 PDF 批注类型")
        if len(rects) > 500:
            raise LiteratureInputError("单条荧光标记区域过多")
        if len(path) > 5000:
            raise LiteratureInputError("单条记号笔笔迹过长")
        if not 0.5 <= float(stroke_width) <= 24:
            raise LiteratureInputError("笔触粗细超出范围")
        normalized_rects: list[dict[str, float]] = []
        for rect in rects:
            if not isinstance(rect, dict):
                continue
            normalized = {
                "x": self._annotation_number(rect.get("x"), name="批注"),
                "y": self._annotation_number(rect.get("y"), name="批注"),
                "width": self._annotation_number(
                    rect.get("width"),
                    name="批注宽度",
                ),
                "height": self._annotation_number(
                    rect.get("height"),
                    name="批注高度",
                ),
            }
            if (
                normalized["width"] > 0
                and normalized["height"] > 0
                and normalized["x"] + normalized["width"] <= 1.001
                and normalized["y"] + normalized["height"] <= 1.001
            ):
                normalized_rects.append(normalized)
        if annotation_type == "highlight" and not normalized_rects:
            raise LiteratureInputError("荧光笔选区坐标无效")
        if (
            annotation_type == "highlight"
            and coordinate_space == "continuous_flow"
            and not anchor.get("blocks")
        ):
            raise LiteratureInputError("连续阅读荧光笔缺少文字锚点")
        normalized_path: list[dict[str, float]] = []
        for point in path:
            if not isinstance(point, dict):
                continue
            normalized_path.append(
                {
                    "x": self._annotation_number(
                        point.get("x"),
                        name="笔迹",
                    ),
                    "y": self._annotation_number(
                        point.get("y"),
                        name="笔迹",
                    ),
                }
            )
        if annotation_type == "marker" and len(normalized_path) < 2:
            raise LiteratureInputError("记号笔笔迹坐标无效")
        boxes = normalized_rects or [
            {
                "x": point["x"],
                "y": point["y"],
                "width": 0.001,
                "height": 0.001,
            }
            for point in normalized_path
        ]
        bbox = {
            "x": round(min(item["x"] for item in boxes), 5),
            "y": round(min(item["y"] for item in boxes), 5),
            "width": round(
                max(
                    item["x"] + item["width"]
                    for item in boxes
                )
                - min(item["x"] for item in boxes),
                5,
            ),
            "height": round(
                max(
                    item["y"] + item["height"]
                    for item in boxes
                )
                - min(item["y"] for item in boxes),
                5,
            ),
        }
        safe_annotation_id = str(annotation_id or "").strip()
        if not safe_annotation_id:
            safe_annotation_id = f"pdfann-{uuid.uuid4().hex[:16]}"
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", safe_annotation_id):
            raise LiteratureInputError("批注 ID 格式无效")
        result = self.store.create_pdf_annotation(
            owner_id,
            annotation_id=safe_annotation_id,
            paper_id=paper_id,
            page_number=int(page_number),
            annotation_type=annotation_type,
            color=color,
            stroke_width=round(float(stroke_width), 3),
            bbox=bbox,
            rects=normalized_rects,
            path=normalized_path,
            selected_text=selected_text.strip()[:5000],
            source_sha256=source_sha256,
            coordinate_space=coordinate_space,
            anchor=anchor,
        )
        return {
            **result,
            "source_changed": bool(
                result.get("source_sha256")
                and result["source_sha256"] != source_sha256
            ),
            "paper_title": paper.get("title", ""),
        }

    def pdf_annotations(
        self,
        owner_id: str,
        paper_id: str,
        *,
        page_number: int | None = None,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        paper = self._find_paper(owner_id, paper_id)
        if paper is None:
            raise LiteraturePaperNotFoundError()
        try:
            _paper, _document, source_sha256, page_count = (
                self._pdf_annotation_context(owner_id, paper_id)
            )
        except LiteratureInputError:
            # Catalog records without an uploaded original have no PDF page
            # annotation surface. Listing their annotations is a valid empty
            # read, not a failed page load.
            return {
                "paper_id": paper_id,
                "page_count": max(1, int(paper.get("page_count") or 1)),
                "source_sha256": "",
                "items": [],
                "count": 0,
                "coordinate_space_counts": {},
                "pdf_export_available": False,
                "supported": False,
            }
        if page_number is not None and not 1 <= page_number <= page_count:
            raise LiteratureInputError("批注页码超出论文页数")
        items = self.store.list_pdf_annotations(
            owner_id,
            paper_id,
            page_number=page_number,
        )
        for item in items:
            item["source_changed"] = bool(
                item.get("source_sha256")
                and item["source_sha256"] != source_sha256
            )
        coordinate_space_counts: dict[str, int] = {}
        for item in items:
            space = str(item.get("coordinate_space") or "pdf_page")
            coordinate_space_counts[space] = (
                coordinate_space_counts.get(space, 0) + 1
            )
        return {
            "paper_id": paper_id,
            "page_count": page_count,
            "source_sha256": source_sha256,
            "items": items,
            "count": len(items),
            "coordinate_space_counts": coordinate_space_counts,
            "pdf_export_available": True,
            "supported": True,
        }

    def delete_pdf_annotation(
        self,
        owner_id: str,
        paper_id: str,
        annotation_id: str,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        item = self.store.delete_pdf_annotation(
            owner_id,
            paper_id,
            annotation_id,
        )
        if item is None:
            raise LiteratureAnnotationNotFoundError()
        return {
            "annotation_id": annotation_id,
            "deleted": True,
            "annotation": item,
        }

    def clear_pdf_annotations(
        self,
        owner_id: str,
        paper_id: str,
        *,
        page_number: int | None = None,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        _paper, _document, _source, page_count = (
            self._pdf_annotation_context(owner_id, paper_id)
        )
        if page_number is not None and not 1 <= page_number <= page_count:
            raise LiteratureInputError("批注页码超出论文页数")
        removed = self.store.clear_pdf_annotations(
            owner_id,
            paper_id,
            page_number=page_number,
        )
        return {
            "paper_id": paper_id,
            "page_number": page_number,
            "deleted_count": len(removed),
            "deleted_items": removed,
        }

    def export_pdf_annotations(
        self,
        owner_id: str,
        paper_id: str,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        paper = self._find_paper(owner_id, paper_id)
        if paper is None:
            raise LiteraturePaperNotFoundError()
        annotations = self.pdf_annotations(owner_id, paper_id)
        return {
            "manifest": {
                "format": "studyforge-pdf-annotations",
                "version": 2,
                "paper_id": paper_id,
                "paper_title": paper.get("title", ""),
                "source_sha256": annotations["source_sha256"],
                "annotation_count": annotations["count"],
                "coordinate_space_counts": annotations[
                    "coordinate_space_counts"
                ],
                "pdf_composited_annotation_count": sum(
                    1
                    for item in annotations["items"]
                    if str(item.get("coordinate_space") or "pdf_page")
                    == "pdf_page"
                ),
                "pdf_composite_export_available": True,
            },
            "annotations": annotations["items"],
        }

    def annotated_pdf(
        self,
        owner_id: str,
        paper_id: str,
    ) -> tuple[bytes, str]:
        owner_id = _owner_id(owner_id)
        paper = self._find_paper(owner_id, paper_id)
        if paper is None:
            raise LiteraturePaperNotFoundError()
        annotations = [
            item
            for item in self.pdf_annotations(owner_id, paper_id)["items"]
            if str(item.get("coordinate_space") or "pdf_page") == "pdf_page"
        ]
        source_path, mime_type, _filename = self.document_file(
            owner_id,
            paper_id,
        )
        if mime_type != "application/pdf":
            raise LiteratureInputError("论文原始资源不是 PDF")
        from pypdf import PdfReader, PdfWriter
        from reportlab.lib.colors import HexColor
        from reportlab.pdfgen import canvas

        colors = {
            "yellow": "#f4c84b",
            "green": "#75b98b",
            "blue": "#69a9d5",
            "pink": "#e29ab0",
            "orange": "#ef9f5a",
            "red": "#d85858",
            "black": "#202020",
        }
        reader = PdfReader(io.BytesIO(source_path.read_bytes()))
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        by_page: dict[int, list[dict[str, Any]]] = {}
        for item in annotations:
            by_page.setdefault(int(item["page_number"]), []).append(item)
        for page_number, page_items in by_page.items():
            if not 1 <= page_number <= len(writer.pages):
                continue
            page = writer.pages[page_number - 1]
            width = float(page.mediabox.width)
            height = float(page.mediabox.height)
            overlay_buffer = io.BytesIO()
            overlay = canvas.Canvas(
                overlay_buffer,
                pagesize=(width, height),
            )
            for item in page_items:
                color = colors.get(item["color"], "#f4c84b")
                if item["annotation_type"] == "highlight":
                    overlay.setFillColor(HexColor(color))
                    overlay.setFillAlpha(0.28)
                    for rect in item.get("rects", []):
                        x = float(rect["x"]) * width
                        y_top = float(rect["y"]) * height
                        rect_width = float(rect["width"]) * width
                        rect_height = float(rect["height"]) * height
                        overlay.rect(
                            x,
                            height - y_top - rect_height,
                            rect_width,
                            rect_height,
                            fill=1,
                            stroke=0,
                        )
                elif item["annotation_type"] == "marker":
                    path = item.get("path", [])
                    if len(path) < 2:
                        continue
                    overlay.setStrokeColor(HexColor(color))
                    overlay.setStrokeAlpha(0.9)
                    overlay.setLineWidth(
                        max(0.5, float(item["stroke_width"]) * width / 1000)
                    )
                    overlay.setLineCap(1)
                    overlay.setLineJoin(1)
                    annotation_path = overlay.beginPath()
                    first = path[0]
                    annotation_path.moveTo(
                        float(first["x"]) * width,
                        height - float(first["y"]) * height,
                    )
                    for point in path[1:]:
                        annotation_path.lineTo(
                            float(point["x"]) * width,
                            height - float(point["y"]) * height,
                        )
                    overlay.drawPath(annotation_path, stroke=1, fill=0)
            overlay.save()
            overlay_buffer.seek(0)
            overlay_reader = PdfReader(overlay_buffer)
            page.merge_page(overlay_reader.pages[0])
        writer.add_metadata(
            {
                "/Title": f"{paper.get('title', paper_id)} (annotated copy)",
                "/Creator": "NovaFlow Literature Annotations",
            }
        )
        output = io.BytesIO()
        writer.write(output)
        safe_name = re.sub(
            r"[^A-Za-z0-9_-]+",
            "-",
            str(paper.get("title") or paper_id),
        ).strip("-")[:80]
        return output.getvalue(), f"{safe_name or paper_id}-annotated.pdf"

    def save_reading_progress(
        self,
        owner_id: str,
        *,
        paper_id: str,
        position_percent: float,
        anchor_text: str,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        return self.store.save_reading_progress(
            owner_id,
            paper_id=paper_id,
            position_percent=position_percent,
            anchor_text=anchor_text,
        )

    def citation(
        self,
        owner_id: str,
        paper_id: str,
        *,
        fmt: str,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        paper = self._find_paper(owner_id, paper_id)
        if paper is None:
            raise LiteraturePaperNotFoundError()
        if fmt not in {"bibtex", "ris"}:
            raise LiteratureInputError("引用格式只支持 BibTeX 或 RIS")
        authors = paper.get("authors") or []
        first_author = (
            re.sub(r"[^A-Za-z0-9]", "", authors[0].split()[0])
            if authors
            else "paper"
        ).lower() or "paper"
        year_value = paper.get("year") or "nd"
        key = f"{first_author}{year_value}"
        title = _citation_value(paper.get("title", ""))
        venue = _citation_value(paper.get("venue", ""))
        doi = _citation_value(
            str(paper.get("doi", "")).removeprefix("https://doi.org/")
        )
        source_url = _citation_value(
            paper.get("source_url") or paper.get("url") or ""
        )
        citation_authors = [_citation_value(author) for author in authors]
        if fmt == "bibtex":
            content = "\n".join(
                [
                    f"@article{{{key},",
                    f"  title = {{{title}}},",
                    f"  author = {{ {' and '.join(citation_authors)} }},",
                    f"  year = {{{year_value}}},",
                    f"  journal = {{{venue}}},",
                    f"  doi = {{{doi}}},",
                    f"  url = {{{source_url}}}",
                    "}",
                    "",
                ]
            )
            filename = f"{key}.bib"
        else:
            authors_ris = "\n".join(
                f"AU  - {author}" for author in citation_authors
            )
            content = "\n".join(
                [
                    "TY  - JOUR",
                    f"TI  - {title}",
                    authors_ris,
                    f"PY  - {year_value}",
                    f"JO  - {venue}",
                    f"DO  - {doi}",
                    f"UR  - {source_url}",
                    "ER  -",
                    "",
                ]
            )
            filename = f"{key}.ris"
        return {
            "paper_id": paper_id,
            "format": fmt,
            "filename": filename,
            "content": content,
        }

    def screening_summary(self, owner_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        saved = self.saved(owner_id)["items"]
        stored = {item["paper_id"]: item for item in self.store.list_screening(owner_id)}
        counts = {
            "pending": 0,
            "included": 0,
            "excluded": 0,
            "full_text": 0,
        }
        items = []
        for paper in saved:
            screening = stored.get(
                paper["paper_id"],
                {
                    "paper_id": paper["paper_id"],
                    "status": "pending",
                    "reason": "",
                    "updated_at": None,
                },
            )
            counts[screening["status"]] = counts.get(
                screening["status"],
                0,
            ) + 1
            items.append({**screening, "title": paper["title"]})
        return {"counts": counts, "total": len(saved), "items": items}

    def set_screening(
        self,
        owner_id: str,
        *,
        paper_id: str,
        status: str,
        reason: str,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        if status not in {"pending", "included", "excluded", "full_text"}:
            raise LiteratureInputError("不支持该文献筛选状态")
        return self.store.set_screening(
            owner_id,
            paper_id=paper_id,
            status=status,
            reason=reason,
        )

    def collections(self, owner_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        items = self.store.list_collections(owner_id)
        return {"items": items, "count": len(items)}

    def create_collection(
        self,
        owner_id: str,
        *,
        name: str,
        description: str,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        clean_name = name.strip()
        if not clean_name:
            raise LiteratureInputError("集合名称不能为空")
        return self.store.create_collection(
            owner_id,
            name=clean_name[:120],
            description=description.strip()[:1000],
        )

    def add_to_collection(
        self,
        owner_id: str,
        collection_id: str,
        paper_id: str,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        return self.store.add_to_collection(owner_id, collection_id, paper_id)

    def remove_from_collection(
        self,
        owner_id: str,
        collection_id: str,
        paper_id: str,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        return self.store.remove_from_collection(
            owner_id,
            collection_id,
            paper_id,
        )

    def delete_collection(
        self,
        owner_id: str,
        collection_id: str,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        deleted = self.store.delete_collection(owner_id, collection_id)
        if not deleted:
            raise LiteratureInputError("文献集合不存在")
        return {"collection_id": collection_id, "deleted": True}

    def review_outline(self, owner_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        saved = self.saved(owner_id)["items"]
        if not saved:
            raise LiteratureInputError("先收藏论文并记录笔记或高亮")
        papers = []
        for paper in saved:
            papers.append(
                {
                    "paper_id": paper["paper_id"],
                    "title": paper["title"],
                    "year": paper.get("year"),
                    "abstract": paper.get("abstract", ""),
                    "method": paper.get("method", ""),
                    "evidence": paper.get("evidence", ""),
                    "limitation": paper.get("limitation", ""),
                    "highlights": self.store.list_highlights(
                        owner_id,
                        paper["paper_id"],
                    ),
                }
            )
        result = self.ai.review_outline(
            owner_id,
            evidence_payload={"papers": papers},
        )
        paper_map = {
            paper["paper_id"]: {
                "title": paper["title"],
                "year": paper.get("year"),
            }
            for paper in saved
        }
        return {**result, "papers": paper_map}

    def citation_graph(
        self,
        owner_id: str,
        paper_id: str,
        *,
        direction: str,
        limit: int = 10,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        paper = self._find_paper(owner_id, paper_id)
        if paper is None:
            raise LiteraturePaperNotFoundError()
        return self.external.citation_graph(
            doi=str(paper.get("doi", "")),
            title=paper["title"],
            openalex_id=str(paper.get("openalex_id", "")),
            direction=direction,
            limit=limit,
        )

    def verify_identifier(self, owner_id: str, paper_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        paper = self._find_paper(owner_id, paper_id)
        if paper is None:
            raise LiteraturePaperNotFoundError()
        return self.external.verify_identifier(
            doi=str(paper.get("doi", "")),
            title=paper["title"],
            year=paper.get("year"),
            openalex_id=str(paper.get("openalex_id", "")),
        )

    def export_csl_json(self, owner_id: str) -> list[dict[str, Any]]:
        owner_id = _owner_id(owner_id)
        items = []
        for paper in self.saved(owner_id)["items"]:
            items.append(
                {
                    "id": paper["paper_id"],
                    "type": "article-journal",
                    "title": paper["title"],
                    "author": [
                        {"literal": author}
                        for author in paper.get("authors", [])
                    ],
                    "issued": (
                        {"date-parts": [[paper["year"]]]}
                        if paper.get("year")
                        else None
                    ),
                    "container-title": paper.get("venue", ""),
                    "DOI": str(paper.get("doi", "")).removeprefix(
                        "https://doi.org/"
                    ),
                    "URL": paper.get("source_url") or paper.get("url", ""),
                    "abstract": paper.get("abstract", ""),
                    "keyword": "，".join(paper.get("tags", [])),
                }
            )
        return items

    def import_csl_json(
        self,
        owner_id: str,
        items: list[dict[str, Any]],
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        if not items:
            raise LiteratureInputError("CSL JSON 中没有文献条目")
        created = 0
        duplicates = 0
        skipped = 0
        paper_ids = []
        for index, item in enumerate(items[:500]):
            if not isinstance(item, dict):
                skipped += 1
                continue
            title = str(item.get("title", "")).strip()
            if not title:
                skipped += 1
                continue
            doi = str(item.get("DOI", "")).strip()
            url = str(item.get("URL", "")).strip()
            if not url and doi:
                url = f"https://doi.org/{doi.removeprefix('https://doi.org/')}"
            authors = []
            for author in item.get("author", []):
                if not isinstance(author, dict):
                    continue
                name = (
                    str(author.get("literal", "")).strip()
                    or " ".join(
                        value
                        for value in (
                            str(author.get("given", "")).strip(),
                            str(author.get("family", "")).strip(),
                        )
                        if value
                    )
                )
                if name:
                    authors.append(name)
            date_parts = (
                (item.get("issued") or {}).get("date-parts")
                if isinstance(item.get("issued"), dict)
                else None
            )
            year_value = (
                date_parts[0][0]
                if date_parts
                and isinstance(date_parts, list)
                and date_parts[0]
                and isinstance(date_parts[0], list)
                else None
            )
            keywords = item.get("keyword", "")
            tags = _clean_tags(
                re.split(r"[,，;；]", keywords)
                if isinstance(keywords, str)
                else keywords
            )
            content_hash = hashlib.sha256(
                f"csl:{title}:{doi}:{url}".encode("utf-8")
            ).hexdigest()
            stored = self.store.create_local_paper(
                owner_id,
                {
                    "title": title[:300],
                    "authors": authors[:30],
                    "year": year_value,
                    "venue": str(item.get("container-title", ""))[:200],
                    "citations": 0,
                    "abstract": re.sub(
                        r"<[^>]+>",
                        " ",
                        str(item.get("abstract", "")),
                    )[:8000],
                    "tags": tags,
                    "method": "",
                    "evidence": "",
                    "limitation": "",
                    "domain": " · ".join(tags[:2]) or "CSL 导入",
                    "extension": "由 CSL JSON 导入，需阅读来源后补充。",
                    "full_text": "",
                    "page_count": 1,
                    "file_name": str(item.get("id") or f"csl-{index + 1}")[:260],
                    "file_type": "csl",
                    "file_size": 0,
                    "source_url": url,
                    "source_status": "csl_import",
                    "source_note": "Zotero/CSL JSON 元数据导入。",
                    "content_sha256": content_hash,
                },
            )
            paper_ids.append(stored["paper_id"])
            if stored.get("duplicate"):
                duplicates += 1
            else:
                created += 1
        return {
            "created": created,
            "duplicates": duplicates,
            "skipped": skipped,
            "paper_ids": paper_ids,
            "message": (
                f"导入 {created} 篇，重复 {duplicates} 篇，跳过 {skipped} 篇。"
            ),
        }

    def translate(
        self,
        owner_id: str,
        *,
        paper_id: str,
        source_text: str,
        scope: str,
        target_language: str,
        force: bool = False,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        if self._find_paper(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        if scope not in {"full_text", "selection"}:
            raise LiteratureInputError("翻译范围只能是全文或选区")
        if target_language not in {"zh-CN", "en"}:
            raise LiteratureInputError("暂只支持中文或英文译文")
        normalized = source_text.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not normalized:
            raise LiteratureInputError("原文不能为空")
        source_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        cached = self.store.find_translation(
            owner_id,
            paper_id=paper_id,
            scope=scope,
            target_language=target_language,
            source_sha256=source_hash,
        )
        if cached is not None and not force:
            return {
                **cached,
                "model": cached.get("model_name", ""),
                "source_length": len(normalized),
                "from_cache": True,
                "message": "已读取相同原文的缓存译文。",
            }
        result = self.ai.translate_full_text(
            owner_id,
            text=normalized,
            target_language=target_language,
            scope=scope,
        )
        saved = self.store.save_translation(
            owner_id,
            paper_id=paper_id,
            scope=scope,
            target_language=target_language,
            source_sha256=source_hash,
            translated_text=result["translated_text"],
            chunk_count=result["chunk_count"],
            provider=result["provider"],
            model_name=result["model"],
        )
        return {
            **saved,
            "model": saved.get("model_name", ""),
            "source_length": len(normalized),
            "from_cache": False,
            "message": (
                "全文已按段落分段翻译；请仍以论文原来源为准核对公式和术语。"
                if scope == "full_text"
                else "选区翻译已完成。"
            ),
        }

    def _validate_translation_request(
        self,
        owner_id: str,
        *,
        paper_id: str,
        source_text: str,
        scope: str,
        target_language: str,
    ) -> tuple[str, str]:
        owner_id = _owner_id(owner_id)
        if self._find_paper(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        if scope not in {"full_text", "selection"}:
            raise LiteratureInputError("翻译范围只能是全文或选区")
        if target_language not in {"zh-CN", "en"}:
            raise LiteratureInputError("暂只支持中文或英文译文")
        normalized = (
            source_text.replace("\r\n", "\n").replace("\r", "\n").strip()
        )
        if not normalized:
            raise LiteratureInputError("原文不能为空")
        if len(normalized) > 120_000:
            raise LiteratureInputError("全文翻译最多支持 120,000 字符")
        return owner_id, normalized

    def _public_translation_job(
        self,
        owner_id: str,
        job: dict[str, Any],
    ) -> dict[str, Any]:
        job = self.translation_manager.expire_timed_out(job)
        result = {
            key: value
            for key, value in job.items()
            if key not in {"source_text", "translated_chunks"}
        }
        result["percent"] = int(job.get("progress") or 0)
        result["total_chunks"] = int(job.get("chunk_count") or 0)
        result["finished_at"] = job.get("completed_at")
        result["result_reference"] = job.get("translation_id")
        result["poll_after_ms"] = TRANSLATION_POLL_RECOMMENDED_MS
        result["retryable"] = job["status"] == "failed"
        if job["status"] == "completed":
            translation = self.store.get_translation_by_id(
                owner_id,
                job.get("translation_id") or "",
            )
            if translation is None:
                translation = self.store.find_translation(
                    owner_id,
                    paper_id=job["paper_id"],
                    scope=job["scope"],
                    target_language=job["target_language"],
                    source_sha256=job["source_sha256"],
                )
            if translation is not None:
                result.update(
                    {
                        **translation,
                        "model": translation.get("model_name", ""),
                        "from_cache": False,
                    }
                )
        return result

    def start_translation_job(
        self,
        owner_id: str,
        *,
        paper_id: str,
        source_text: str,
        scope: str,
        target_language: str,
        force: bool = False,
    ) -> dict[str, Any]:
        owner_id, normalized = self._validate_translation_request(
            owner_id,
            paper_id=paper_id,
            source_text=source_text,
            scope=scope,
            target_language=target_language,
        )
        source_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        request_key = hashlib.sha256(
            f"{paper_id}\0{scope}\0{target_language}\0{source_hash}".encode(
                "utf-8"
            )
        ).hexdigest()
        if not force:
            cached = self.store.find_translation(
                owner_id,
                paper_id=paper_id,
                scope=scope,
                target_language=target_language,
                source_sha256=source_hash,
            )
            if cached is not None:
                return {
                    **cached,
                    "status": "completed",
                    "job_id": None,
                    "progress": 100,
                    "percent": 100,
                    "request_key": request_key,
                    "from_cache": True,
                    "deduplicated": False,
                    "retryable": False,
                    "poll_after_ms": TRANSLATION_POLL_RECOMMENDED_MS,
                    "message": "已读取相同原文的缓存译文。",
                }
        if not self.ai.is_configured:
            raise LiteratureAIConfigurationError()
        job, deduplicated = self.store.create_translation_job(
            owner_id,
            paper_id=paper_id,
            scope=scope,
            target_language=target_language,
            source_sha256=source_hash,
            source_text=normalized,
            request_key=request_key,
            max_active_jobs=TRANSLATION_MAX_ACTIVE_JOBS,
            max_active_jobs_per_owner=TRANSLATION_MAX_ACTIVE_JOBS_PER_OWNER,
            reuse_completed_job=not force,
        )
        self.translation_manager.submit(owner_id, job["job_id"])
        self.store.prune_translation_jobs(owner_id)
        result = self._public_translation_job(owner_id, job)
        result["deduplicated"] = deduplicated
        result["message"] = (
            "已复用正在执行的翻译任务。"
            if deduplicated
            else "翻译任务已进入后台队列。"
        )
        return result

    def translation_job(self, owner_id: str, job_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        job = self.store.get_translation_job(owner_id, job_id=job_id)
        if job is None:
            raise LiteratureTranslationJobNotFoundError()
        return self._public_translation_job(owner_id, job)

    def latest_translation_job(
        self,
        owner_id: str,
        *,
        paper_id: str,
        scope: str = "full_text",
        target_language: str = "zh-CN",
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        if self._find_paper(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        job = self.store.get_latest_translation_job(
            owner_id,
            paper_id=paper_id,
            scope=scope,
            target_language=target_language,
        )
        if job is None:
            source_text = ""
            paper = self._find_paper(
                owner_id,
                paper_id,
                include_full_text=True,
            )
            if paper is not None:
                source_text = str(
                    paper.get("full_text") or paper.get("abstract") or ""
                ).strip()
            if source_text:
                source_hash = hashlib.sha256(
                    source_text.encode("utf-8")
                ).hexdigest()
                cached = self.store.find_translation(
                    owner_id,
                    paper_id=paper_id,
                    scope=scope,
                    target_language=target_language,
                    source_sha256=source_hash,
                )
                if cached is not None:
                    return {
                        **cached,
                        "status": "completed",
                        "job_id": None,
                        "progress": 100,
                        "percent": 100,
                        "from_cache": True,
                        "retryable": False,
                        "poll_after_ms": TRANSLATION_POLL_RECOMMENDED_MS,
                    }
            return {
                "status": "idle",
                "job_id": None,
                "paper_id": paper_id,
                "scope": scope,
                "target_language": target_language,
            }
        if job["status"] == "queued":
            self.translation_manager.submit(owner_id, job["job_id"])
        return self._public_translation_job(owner_id, job)

    def retry_translation_job(self, owner_id: str, job_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        if not self.ai.is_configured:
            raise LiteratureAIConfigurationError()
        job = self.store.get_translation_job(owner_id, job_id=job_id)
        if job is None:
            raise LiteratureTranslationJobNotFoundError()
        if job["status"] in {"queued", "running"}:
            self.translation_manager.submit(owner_id, job_id)
            result = self._public_translation_job(owner_id, job)
            result["deduplicated"] = True
            return result
        if job["status"] == "completed":
            return self._public_translation_job(owner_id, job)
        if job["status"] == "cancelled":
            raise LiteratureTranslationJobConflictError("已取消任务不能重试")
        retried = self.store.retry_translation_job(owner_id, job_id)
        if retried is None:
            raise LiteratureInputError("当前翻译任务状态不能重试")
        self.translation_manager.submit(owner_id, job_id)
        return {
            **self._public_translation_job(owner_id, retried),
            "deduplicated": False,
            "message": "已从最后一个成功分块继续翻译。",
        }

    def resume_translation_job(
        self,
        owner_id: str,
        *,
        paper_id: str,
        job_id: str | None = None,
        request_key: str | None = None,
        scope: str = "full_text",
        target_language: str = "zh-CN",
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        if self._find_paper(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        job = None
        if job_id:
            job = self.store.get_translation_job(owner_id, job_id=job_id)
        if job is None and request_key:
            job = self.store.get_translation_job_by_request_key(
                owner_id,
                request_key=request_key,
            )
        if job is None:
            job = self.store.get_latest_translation_job(
                owner_id,
                paper_id=paper_id,
                scope=scope,
                target_language=target_language,
            )
        if job is not None:
            if job["paper_id"] != paper_id:
                raise LiteratureTranslationJobConflictError(
                    "恢复的任务不属于当前论文"
                )
            if job["status"] == "queued":
                self.translation_manager.submit(owner_id, job["job_id"])
            return {
                **self._public_translation_job(owner_id, job),
                "recovered": True,
            }
        paper = self._find_paper(
            owner_id,
            paper_id,
            include_full_text=True,
        )
        source_text = str(
            (paper or {}).get("full_text")
            or (paper or {}).get("abstract")
            or ""
        ).strip()
        if source_text:
            source_hash = hashlib.sha256(
                source_text.encode("utf-8")
            ).hexdigest()
            cached = self.store.find_translation(
                owner_id,
                paper_id=paper_id,
                scope=scope,
                target_language=target_language,
                source_sha256=source_hash,
            )
            if cached is not None:
                return {
                    **cached,
                    "status": "completed",
                    "job_id": None,
                    "progress": 100,
                    "percent": 100,
                    "from_cache": True,
                    "retryable": False,
                    "recovered": True,
                    "poll_after_ms": TRANSLATION_POLL_RECOMMENDED_MS,
                }
        return {
            "status": "idle",
            "job_id": None,
            "paper_id": paper_id,
            "scope": scope,
            "target_language": target_language,
            "recovered": False,
        }

    def translation_result(
        self,
        owner_id: str,
        job_id: str,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        job = self.store.get_translation_job(owner_id, job_id=job_id)
        if job is None:
            raise LiteratureTranslationJobNotFoundError()
        if job["status"] != "completed":
            raise LiteratureTranslationJobConflictError(
                "翻译任务尚未成功完成"
            )
        translation = self.store.get_translation_by_id(
            owner_id,
            job.get("translation_id") or "",
        )
        if translation is None:
            translation = self.store.find_translation(
                owner_id,
                paper_id=job["paper_id"],
                scope=job["scope"],
                target_language=job["target_language"],
                source_sha256=job["source_sha256"],
            )
        if translation is None:
            raise LiteratureTranslationJobConflictError(
                "任务已完成但译文引用不存在，请重新翻译"
            )
        return {
            **translation,
            "job_id": job_id,
            "status": "completed",
            "percent": 100,
            "model": translation.get("model_name", ""),
            "from_cache": False,
        }

    def cancel_translation_job(
        self,
        owner_id: str,
        job_id: str,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        job = self.store.get_translation_job(owner_id, job_id=job_id)
        if job is None:
            raise LiteratureTranslationJobNotFoundError()
        if job["status"] == "cancelled":
            return self._public_translation_job(owner_id, job)
        if job["status"] not in {"queued", "running"}:
            raise LiteratureTranslationJobConflictError(
                "只有等待中或运行中的任务可以取消"
            )
        cancelled = self.store.update_translation_job(
            owner_id,
            job_id,
            status="cancelled",
            error_code="literature_translation_cancelled",
            error_message="用户主动取消翻译任务",
        )
        return self._public_translation_job(owner_id, cancelled)

    def shutdown_translations(self, *, wait: bool = False) -> None:
        self.translation_manager.shutdown(wait=wait)
        self._image_analysis_executor.shutdown(
            wait=wait,
            cancel_futures=True,
        )

    def lookup(
        self,
        owner_id: str,
        *,
        paper_id: str,
        selected_text: str,
        context: str,
        target_language: str = "zh-CN",
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        paper = self._find_paper(owner_id, paper_id)
        if paper is None:
            raise LiteraturePaperNotFoundError()
        selection = selected_text.strip()
        if not selection:
            raise LiteratureInputError("请先选择需要查询的词或短语")
        if len(selection) > 160:
            raise LiteratureInputError("一次查词最多选择 160 个字符")
        if target_language not in {"zh-CN", "en"}:
            raise LiteratureInputError("暂只支持中文或英文释义")
        effective_context = context.strip() or " ".join(
            [
                paper["title"],
                paper.get("abstract", ""),
                paper.get("method", ""),
                paper.get("evidence", ""),
                paper.get("limitation", ""),
            ]
        )
        result = self.ai.lookup_in_context(
            owner_id,
            selected_text=selection,
            context=effective_context,
            target_language=target_language,
        )
        return {
            "paper_id": paper_id,
            "selected_text": selection,
            "context_used": effective_context[:1000],
            "target_language": target_language,
            **result,
        }

    def _literature_files_root(self) -> Path:
        return self.store.path.parent / "literature_files"

    def _document_directory(self, owner_id: str, paper_id: str) -> Path:
        owner_key = hashlib.sha256(owner_id.encode("utf-8")).hexdigest()[:24]
        paper_key = re.sub(r"[^A-Za-z0-9_-]", "_", paper_id)[:100]
        return self._literature_files_root() / owner_key / paper_key

    @staticmethod
    def _asset_mime(filename: str, fallback: str = "application/octet-stream") -> str:
        return mimetypes.guess_type(filename)[0] or fallback

    def _attach_image_records(
        self,
        layout: dict[str, Any],
        *,
        paper_id: str,
        source_type: str,
        assets_by_id: dict[str, dict[str, Any]],
    ) -> None:
        for page in layout.get("pages", []):
            image_index = 0
            page_number = int(page.get("page_number") or 1)
            for block in page.get("blocks", []):
                if block.get("type") == "image":
                    image_index += 1
                    self._decorate_image_record(
                        block,
                        paper_id=paper_id,
                        source_type=source_type,
                        page_number=page_number,
                        image_index=image_index,
                        asset=assets_by_id.get(block.get("asset_id", "")),
                    )
                    page_width = float(
                        page.get("page_width") or page.get("width") or 0
                    )
                    page_height = float(
                        page.get("page_height") or page.get("height") or 0
                    )
                    if page_width > 0 and page_height > 0:
                        bbox = block.get("bbox") or [0, 0, 0, 0]
                        coverage = max(
                            0.0,
                            (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]),
                        ) / max(1.0, page_width * page_height)
                        if (
                            coverage >= 0.82
                            and page.get("text_layer", {}).get("needs_ocr")
                        ):
                            block["image_role"] = "page_scan"
                elif block.get("type") == "table":
                    for cell_image in block.get("cell_images", []):
                        image_index += 1
                        self._decorate_image_record(
                            cell_image,
                            paper_id=paper_id,
                            source_type=source_type,
                            page_number=page_number,
                            image_index=image_index,
                            asset=assets_by_id.get(
                                cell_image.get("asset_id", "")
                            ),
                            table_block_id=block.get("block_id"),
                            table_caption=(
                                block.get("caption_text")
                                or block.get("title")
                                or ""
                            ),
                            table_number=block.get("table_number"),
                            table_related_text=block.get("text", ""),
                            reading_order=block.get("reading_order"),
                        )

    @staticmethod
    def _decorate_image_record(
        item: dict[str, Any],
        *,
        paper_id: str,
        source_type: str,
        page_number: int,
        image_index: int,
        asset: dict[str, Any] | None,
        table_block_id: str | None = None,
        table_caption: str = "",
        table_number: str | None = None,
        table_related_text: str = "",
        reading_order: int | None = None,
    ) -> None:
        figure_number = item.get("figure_number")
        figure_suffix = (
            str(figure_number).casefold().replace(" ", "_")
            if figure_number
            else f"img{image_index:02d}"
        )
        figure_suffix = re.sub(r"[^A-Za-z0-9_-]+", "_", figure_suffix)
        image_id = (
            f"{paper_id}_p{page_number}_{figure_suffix}_i{image_index:02d}"
        )
        item["image_id"] = image_id
        if item.get("subfigures"):
            for subfigure in item["subfigures"]:
                label = str(subfigure.get("label", "")).strip().lower()
                if not label:
                    continue
                subfigure["image_id"] = f"{image_id}_sub_{label}"
                subfigure["parent_image_id"] = image_id
                subfigure["bbox"] = item.get("bbox")
                subfigure["geometry_status"] = "within_parent_image"
        item["paper_id"] = paper_id
        item["page_number"] = page_number
        item["image_index"] = image_index
        if reading_order is not None:
            item["reading_order"] = reading_order
        item["source_type"] = source_type
        item["asset_path"] = asset.get("relative_path", "") if asset else ""
        item["image_path"] = (
            f"/api/v1/literature/papers/{paper_id}/assets/"
            f"{item.get('asset_id', '')}"
            if item.get("asset_id")
            else ""
        )
        item["original_page_url"] = (
            f"/api/v1/literature/papers/{paper_id}/original"
            f"#page={page_number}"
        )
        item["width"] = int(asset.get("width") or 0) if asset else 0
        item["height"] = int(asset.get("height") or 0) if asset else 0
        item["content_sha256"] = (
            asset.get("content_sha256", "") if asset else ""
        )
        item["is_decorative"] = bool(
            item.get("is_decorative")
            or (asset.get("is_decorative") if asset else False)
        )
        item["image_role"] = (
            "background_or_logo"
            if item["is_decorative"]
            else item.get("image_role") or "figure_candidate"
        )
        item.setdefault("caption", item.get("caption_text", ""))
        if table_caption and not item.get("caption"):
            item["caption"] = table_caption
        item.setdefault("caption_text", item.get("caption", ""))
        item.setdefault(
            "figure_number",
            f"Table {table_number}" if table_number else None,
        )
        item.setdefault("related_text", "")
        if table_related_text and not item.get("related_text"):
            item["related_text"] = table_related_text[:1600]
        item.setdefault("vision_status", "pending")
        item.setdefault("vision_requested", False)
        item.setdefault("description", "")
        item.setdefault("layout_confidence", item.get("confidence"))
        item.setdefault("vision_confidence", None)
        item.setdefault("placement", asset.get("placement", "embedded") if asset else "embedded")
        if table_block_id:
            item["table_block_id"] = table_block_id

    def _persist_document(
        self,
        owner_id: str,
        paper_id: str,
        *,
        filename: str,
        content: bytes,
        extracted: Any,
    ) -> dict[str, Any]:
        directory = self._document_directory(owner_id, paper_id)
        directory.mkdir(parents=True, exist_ok=True)
        original_name = f"original{Path(filename).suffix.lower() or '.bin'}"
        original_file = directory / original_name
        original_file.write_bytes(content)
        relative_directory = directory.relative_to(self.store.path.parent)
        assets: list[dict[str, Any]] = []
        layout = deepcopy(extracted.layout)
        expected_files = {original_name}
        for asset in extracted.assets:
            target = directory / asset.filename
            target.write_bytes(asset.content)
            expected_files.add(asset.filename)
            relative_path = (relative_directory / asset.filename).as_posix()
            content_sha256 = asset.content_sha256 or hashlib.sha256(
                asset.content
            ).hexdigest()
            assets.append(
                {
                    "asset_id": asset.asset_id,
                    "relative_path": relative_path,
                    "mime_type": asset.mime_type,
                    "kind": asset.kind,
                    "page_number": asset.page_number,
                    "bbox": asset.bbox,
                    "caption_block_id": asset.caption_block_id,
                    "content_sha256": content_sha256,
                    "width": asset.width,
                    "height": asset.height,
                    "is_decorative": asset.is_decorative,
                    "image_role": asset.image_role,
                    "placement": asset.placement,
                }
            )
        assets_by_id = {
            asset["asset_id"]: asset for asset in assets
        }
        self._attach_image_records(
            layout,
            paper_id=paper_id,
            source_type=extracted.file_type,
            assets_by_id=assets_by_id,
        )
        layout["image_filter"] = classify_document_images(
            layout.get("pages", []),
            assets_by_id=assets_by_id,
        )
        for page in layout.get("pages", []):
            for block in page.get("blocks", []):
                if block.get("asset_id"):
                    block["asset_url"] = (
                        f"/api/v1/literature/papers/{paper_id}/assets/"
                        f"{block['asset_id']}"
                    )
            if page.get("render_asset_id"):
                page["render_url"] = (
                    f"/api/v1/literature/papers/{paper_id}/pages/"
                    f"{int(page.get('page_number') or 1)}"
                    if extracted.file_type == "pdf"
                    else (
                        f"/api/v1/literature/papers/{paper_id}/assets/"
                        f"{page['render_asset_id']}"
                    )
                )
        for existing in directory.iterdir():
            if (
                existing.is_file()
                and existing.name not in expected_files
                and existing.resolve().is_relative_to(directory.resolve())
            ):
                existing.unlink()
        return self.store.save_document(
            owner_id,
            paper_id=paper_id,
            original_path=(relative_directory / original_name).as_posix(),
            original_mime_type=self._asset_mime(
                original_name,
                "application/pdf" if extracted.file_type == "pdf" else "application/octet-stream",
            ),
            original_filename=Path(filename).name,
            layout=layout,
            assets=assets,
        )

    def document(self, owner_id: str, paper_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        if self._find_paper(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        document = self.store.get_document(owner_id, paper_id)
        if document is None:
            return {
                "paper_id": paper_id,
                "available": False,
                "message": "该论文没有可用的结构化版面，可能来自外部元数据导入。",
                "layout": None,
            }
        document["available"] = True
        document["original_url"] = (
            f"/api/v1/literature/papers/{paper_id}/original"
        )
        document["asset_count"] = len(document["assets"])
        for page in document["layout"].get("pages", []):
            by_id = {
                block["block_id"]: block
                for block in page.get("blocks", [])
                if block.get("block_id")
            }
            for block in page.get("blocks", []):
                caption_id = block.get("caption_block_id")
                if caption_id and caption_id in by_id:
                    block["caption_text"] = by_id[caption_id].get("text", "")
                if block.get("type") == "image":
                    block["alt_text"] = (
                        block.get("caption_text")
                        or f"第 {block.get('page_number', 1)} 页原始图片"
                    )
                    block.pop("asset_path", None)
                for cell_image in block.get("cell_images", []):
                    cell_image.pop("asset_path", None)
            if (
                str(document.get("original_mime_type") or "")
                .casefold()
                .startswith("application/pdf")
                and not page.get("render_url")
            ):
                page["render_url"] = (
                    f"/api/v1/literature/papers/{paper_id}/pages/"
                    f"{int(page.get('page_number') or 1)}"
                )
        for asset in document["assets"].values():
            asset.pop("relative_path", None)
        image_records = self._document_image_records(
            document,
            paper_id=paper_id,
        )
        visible_image_records = [
            record
            for record in image_records
            if record.get("visible_in_reading", not record.get("is_decorative"))
        ]
        document["images"] = [
            {
                **{
                    key: value
                    for key, value in record.items()
                    if key != "asset_path"
                },
                "confidence": record.get("vision_confidence"),
            }
            for record in visible_image_records
        ]
        document["image_count"] = len(document["images"])
        document["hidden_image_count"] = (
            len(image_records) - len(visible_image_records)
        )
        document["image_filter"] = document["layout"].get("image_filter") or {}
        document.pop("original_path", None)
        return document

    def paper_page_image(
        self,
        owner_id: str,
        paper_id: str,
        *,
        page_number: int,
        width: int = 1200,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        paper = self._find_paper(owner_id, paper_id)
        if paper is None:
            raise LiteraturePaperNotFoundError()
        if str(paper.get("file_type") or "").casefold() != "pdf":
            raise LiteratureInputError("这篇论文不是原始 PDF")
        page_count = max(1, int(paper.get("page_count") or 1))
        if page_number < 1 or page_number > page_count:
            raise LiteratureInputError(
                f"页码应在 1 到 {page_count} 之间"
            )
        path, mime_type, _filename = self.document_file(
            owner_id,
            paper_id,
        )
        if mime_type != "application/pdf":
            raise LiteratureInputError("论文原始资源不是 PDF")
        return render_pdf_page(
            path.read_bytes(),
            page_number=page_number,
            width=width,
            work_dir=self.store.path.parent / ".pdf-render",
        )

    def paper_file(
        self,
        owner_id: str,
        paper_id: str,
    ) -> dict[str, Any]:
        path, mime_type, filename = self.document_file(owner_id, paper_id)
        return {
            "content": path.read_bytes(),
            "mime_type": mime_type,
            "file_name": filename,
        }

    def document_file(
        self,
        owner_id: str,
        paper_id: str,
        *,
        asset_id: str | None = None,
    ) -> tuple[Path, str, str]:
        owner_id = _owner_id(owner_id)
        if self._find_paper(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        document = self.store.get_document(owner_id, paper_id)
        if document is None:
            raise LiteratureInputError("该论文没有保存原始文件")
        if asset_id is None:
            relative_path = document["original_path"]
            mime_type = document["original_mime_type"]
            filename = document["original_filename"]
        else:
            asset = document["assets"].get(asset_id)
            if asset is None:
                raise LiteratureInputError("论文图片资源不存在")
            relative_path = asset["relative_path"]
            mime_type = asset["mime_type"]
            filename = Path(relative_path).name
        root = self.store.path.parent.resolve()
        path = (self.store.path.parent / relative_path).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise LiteratureInputError("论文资源路径无效")
        return path, mime_type, filename

    def refresh_document_ocr(
        self,
        owner_id: str,
        paper_id: str,
        *,
        page_numbers: list[int] | None = None,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        paper = self.store.get_local_paper(
            owner_id,
            paper_id=paper_id,
            include_full_text=True,
        )
        if paper is None:
            raise LiteraturePaperNotFoundError("只能重新识别当前用户导入的本地论文")
        if paper.get("file_type") != "pdf":
            raise LiteratureInputError("OCR 重新识别只适用于 PDF")
        document = self.store.get_document(owner_id, paper_id)
        if document is None:
            raise LiteratureInputError("缺少原始 PDF，无法重新识别")
        original_path = (self.store.path.parent / document["original_path"]).resolve()
        root = self.store.path.parent.resolve()
        if not original_path.is_relative_to(root) or not original_path.is_file():
            raise LiteratureInputError("原始 PDF 路径无效")
        requested_pages = {
            page for page in (page_numbers or []) if page > 0
        }
        available_pages = {
            int(page["page_number"])
            for page in document["layout"].get("pages", [])
        }
        if requested_pages - available_pages:
            raise LiteratureInputError("OCR 页码超出原始 PDF 页面范围")
        extracted = extract_local_paper(
            document["original_filename"],
            original_path.read_bytes(),
            force_ocr_pages=requested_pages or None,
        )
        if requested_pages:
            previous_pages = {
                int(page["page_number"]): page
                for page in document["layout"].get("pages", [])
            }
            for page in extracted.layout.get("pages", []):
                page_number = int(page["page_number"])
                if page_number not in requested_pages and page_number in previous_pages:
                    page.clear()
                    page.update(deepcopy(previous_pages[page_number]))
            extracted.layout["pages"].sort(
                key=lambda page: int(page["page_number"])
            )
            extracted.layout["quality"] = build_document_quality_report(
                extracted.layout
            )
            refreshed_text = "\n\n".join(
                str(page.get("text", ""))
                for page in extracted.layout["pages"]
                if page.get("text")
            )
            extracted = type(extracted)(
                text=refreshed_text,
                title=extracted.title,
                page_count=extracted.page_count,
                file_type=extracted.file_type,
                file_size=extracted.file_size,
                layout=extracted.layout,
                assets=extracted.assets,
            )
        analysis = build_local_analysis(
            extracted.text,
            provided={},
            layout=extracted.layout,
        )
        self._persist_document(
            owner_id,
            paper_id,
            filename=document["original_filename"],
            content=original_path.read_bytes(),
            extracted=extracted,
        )
        self.store.update_local_paper_content(
            owner_id,
            paper_id,
            {
                "full_text": extracted.text,
                "page_count": extracted.page_count,
                **analysis,
            },
        )
        self.store.save_document_analysis(owner_id, paper_id, {})
        refreshed = self.store.get_document(owner_id, paper_id)
        ocr = (refreshed or {}).get("layout", {}).get("ocr", {})
        return {
            "paper_id": paper_id,
            "page_numbers": page_numbers or [],
            "ocr": ocr,
            "message": (
                "已重新执行 OCR；仍为低置信度的页面已明确标记。"
                if ocr.get("available")
                else "本机未安装 OCR 引擎，原始 PDF 已保留。"
            ),
        }

    def reparse_document_page(
        self,
        owner_id: str,
        paper_id: str,
        *,
        page_number: int,
        bbox: list[float] | None = None,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        if page_number < 1:
            raise LiteratureInputError("PDF 页码必须大于 0")
        if bbox is not None:
            if (
                len(bbox) != 4
                or bbox[2] <= bbox[0]
                or bbox[3] <= bbox[1]
            ):
                raise LiteratureInputError("OCR 区域坐标无效")
        document = self.store.get_document(owner_id, paper_id)
        if document is None:
            raise LiteratureInputError("该论文没有可重新解析的原始 PDF")
        pages = {
            int(page["page_number"]): page
            for page in document["layout"].get("pages", [])
        }
        page = pages.get(page_number)
        if page is None:
            raise LiteratureInputError("重新解析的页码不存在")
        if bbox is not None and (
            bbox[0] < 0
            or bbox[1] < 0
            or bbox[2] > float(page.get("page_width") or page.get("width") or 0)
            or bbox[3] > float(page.get("page_height") or page.get("height") or 0)
        ):
            raise LiteratureInputError("OCR 区域超出 PDF 页面范围")
        original_path = (
            self.store.path.parent / document["original_path"]
        ).resolve()
        root = self.store.path.parent.resolve()
        if not original_path.is_relative_to(root) or not original_path.is_file():
            raise LiteratureInputError("原始 PDF 路径无效")
        if bbox is None:
            result = self.refresh_document_ocr(
                owner_id,
                paper_id,
                page_numbers=[page_number],
            )
            refreshed = self.store.get_document(owner_id, paper_id)
            page = next(
                item
                for item in refreshed["layout"]["pages"]
                if int(item["page_number"]) == page_number
            )
            return {
                **result,
                "page": page,
                "quality": page.get("quality"),
            }
        content = original_path.read_bytes()
        region = ocr_pdf_region(
            content,
            page_number=page_number,
            bbox=bbox,
        )
        merge_ocr_region_into_page(page, region)
        document["layout"]["quality"] = build_document_quality_report(
            document["layout"]
        )
        self.store.save_document_analysis(
            owner_id,
            paper_id,
            {},
            layout=document["layout"],
        )
        refreshed_text = "\n\n".join(
            str(item.get("text", ""))
            for item in document["layout"].get("pages", [])
            if item.get("text")
        )
        self.store.update_local_paper_content(
            owner_id,
            paper_id,
            {"full_text": refreshed_text},
        )
        return {
            "paper_id": paper_id,
            "page_number": page_number,
            "page": page,
            "quality": page.get("quality"),
            "ocr": {
                "engine": region["engine"],
                "confidence": region["confidence"],
                "needs_review": region["needs_review"],
            },
            "message": "已重新识别选定区域并保留 OCR 坐标。",
        }

    def _analysis_evidence(
        self,
        document: dict[str, Any] | None,
        paper: dict[str, Any],
    ) -> tuple[list[list[dict[str, Any]]], dict[str, dict[str, Any]]]:
        raw_items: list[dict[str, Any]] = []
        counter = 1
        current_section = ""
        if document is not None:
            for page in document.get("layout", {}).get("pages", []):
                for block in page.get("blocks", []):
                    if block.get("type") in {"header", "footer"}:
                        continue
                    if block.get("type") == "heading":
                        current_section = str(
                            block.get("text") or ""
                        ).strip()[:300]
                    if block.get("type") == "image":
                        analysis = block.get("vision_analysis") or {}
                        if block.get("vision_status") != "completed":
                            continue
                        text = "\n".join(
                            item
                            for item in (
                                f"{block.get('figure_number') or 'Figure'} "
                                f"{block.get('caption') or ''}".strip(),
                                str(analysis.get("main_content", "")),
                                str(analysis.get("method_relation", "")),
                                str(analysis.get("body_relation", "")),
                                block.get("related_text", ""),
                            )
                            if item
                        ).strip()
                        evidence_kind = "image_analysis"
                    else:
                        text = str(
                            block.get("text")
                            or block.get("markdown")
                            or ""
                        ).strip()
                        evidence_kind = "text"
                    if block.get("type") == "table":
                        for cell_image in block.get("cell_images", []):
                            analysis = cell_image.get("vision_analysis") or {}
                            if cell_image.get("vision_status") != "completed":
                                continue
                            image_text = "\n".join(
                                item
                                for item in (
                                    cell_image.get("caption", ""),
                                    str(analysis.get("main_content", "")),
                                    str(analysis.get("method_relation", "")),
                                )
                                if item
                            ).strip()
                            if image_text:
                                evidence_id = f"E{counter:04d}"
                                raw_items.append(
                                    {
                                        "evidence_id": evidence_id,
                                        "paper_id": paper["paper_id"],
                                        "page_number": page.get("page_number", 1),
                                        "block_id": block.get("block_id"),
                                        "image_id": cell_image.get("image_id"),
                                        "asset_id": cell_image.get("asset_id"),
                                        "figure_number": cell_image.get(
                                            "figure_number"
                                        ),
                                        "section": current_section,
                                        "type": "image",
                                        "kind": "image_analysis",
                                        "text": image_text[:4000],
                                    }
                                )
                                counter += 1
                    if not text or "⟦SCANNED_PAGE:" in text:
                        continue
                    for offset in range(0, len(text), 4000):
                        excerpt = text[offset : offset + 4000].strip()
                        if not excerpt:
                            continue
                        evidence_id = f"E{counter:04d}"
                        raw_items.append(
                            {
                                "evidence_id": evidence_id,
                                "paper_id": paper["paper_id"],
                                "page_number": page.get("page_number", 1),
                                "block_id": block.get("block_id"),
                                "image_id": block.get("image_id"),
                                "asset_id": block.get("asset_id"),
                                "figure_number": block.get("figure_number"),
                                "caption": block.get("caption", ""),
                                "section": current_section,
                                "type": block.get("type", "text"),
                                "kind": evidence_kind,
                                "text": excerpt,
                            }
                        )
                        counter += 1
        if not raw_items:
            text = str(paper.get("full_text") or paper.get("abstract") or "").strip()
            if "⟦SCANNED_PAGE:" in text and len(text) < 1000:
                text = ""
            for offset in range(0, min(len(text), 120_000), 4000):
                excerpt = text[offset : offset + 4000].strip()
                if excerpt:
                    evidence_id = f"E{counter:04d}"
                    raw_items.append(
                        {
                            "evidence_id": evidence_id,
                            "paper_id": paper["paper_id"],
                            "page_number": 1,
                            "block_id": None,
                            "section": "",
                            "type": "text",
                            "kind": "text",
                            "text": excerpt,
                        }
                    )
                    counter += 1
        self._attach_figure_evidence_chains(raw_items)
        lookup = {item["evidence_id"]: item for item in raw_items}
        batches: list[list[dict[str, Any]]] = []
        current: list[dict[str, Any]] = []
        current_chars = 0
        for item in raw_items:
            size = len(item["text"])
            if current and (
                current_chars + size > 18_000 or len(current) >= 10
            ):
                batches.append(current)
                current = []
                current_chars = 0
            current.append(item)
            current_chars += size
        if current:
            batches.append(current)
        return batches, lookup

    @staticmethod
    def _attach_figure_evidence_chains(
        raw_items: list[dict[str, Any]],
    ) -> None:
        figure_ref_pattern = re.compile(
            r"\b(?:fig(?:ure)?\.?)\s*(\d{1,4})\b",
            flags=re.IGNORECASE,
        )
        text_items: list[tuple[dict[str, Any], set[str]]] = []
        for item in raw_items:
            if item.get("kind") == "image_analysis":
                continue
            refs = set(figure_ref_pattern.findall(str(item.get("text", ""))))
            if refs:
                text_items.append((item, refs))
                item["figure_references"] = sorted(refs, key=int)
        for item in raw_items:
            if item.get("kind") != "image_analysis":
                continue
            figure_text = (
                f"{item.get('figure_number') or ''} "
                f"{item.get('caption') or ''} "
                f"{item.get('text') or ''}"
            )
            match = figure_ref_pattern.search(figure_text)
            figure_number = match.group(1) if match else ""
            references = [
                text_item
                for text_item, refs in text_items
                if figure_number and figure_number in refs
            ]
            section = str(item.get("section") or "")
            section_lower = section.casefold()
            if any(
                token in section_lower
                for token in (
                    "experiment",
                    "evaluation",
                    "result",
                    "ablation",
                    "benchmark",
                )
            ):
                related_section = "experiment"
            elif any(
                token in section_lower
                for token in ("method", "approach", "architecture", "model")
            ):
                related_section = "method"
            else:
                related_section = "unclassified"
            item["evidence_chain"] = {
                "summary_evidence_id": item["evidence_id"],
                "image_id": item.get("image_id"),
                "asset_id": item.get("asset_id"),
                "page_number": item.get("page_number"),
                "figure_number": (
                    f"Figure {figure_number}" if figure_number else ""
                ),
                "caption": str(item.get("caption") or "")[:1200],
                "body_reference_evidence_ids": [
                    reference["evidence_id"] for reference in references[:8]
                ],
                "body_reference_quotes": [
                    str(reference.get("text", ""))[:800]
                    for reference in references[:8]
                ],
                "related_section": related_section,
                "section_heading": section,
            }

    @staticmethod
    def _persist_figure_evidence_chains(
        document: dict[str, Any],
        evidence_lookup: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        chains = [
            item["evidence_chain"]
            for item in evidence_lookup.values()
            if isinstance(item.get("evidence_chain"), dict)
        ]
        by_image: dict[str, dict[str, Any]] = {
            str(chain.get("image_id")): chain
            for chain in chains
            if chain.get("image_id")
        }
        for page in document.get("layout", {}).get("pages", []):
            for block in page.get("blocks", []):
                records = [block]
                records.extend(block.get("cell_images", []))
                for record in records:
                    chain = by_image.get(str(record.get("image_id") or ""))
                    if chain is not None:
                        record["evidence_chain"] = chain
        return chains

    def analyze_document(
        self,
        owner_id: str,
        paper_id: str,
        *,
        force: bool = False,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        paper = self._find_paper(
            owner_id,
            paper_id,
            include_full_text=True,
        )
        if paper is None:
            raise LiteraturePaperNotFoundError()
        document = self.store.get_document(owner_id, paper_id)
        cached_analysis = (
            document.get("analysis")
            if document is not None
            else {}
        ) or {}
        cache_matches = (
            cached_analysis.get("prompt_version") == ANALYSIS_PROMPT_VERSION
            and cached_analysis.get("model") == self.ai.model_name
        )
        if cached_analysis and not force and cache_matches:
            return {
                **cached_analysis,
                "from_cache": True,
            }
        batches, evidence_lookup = self._analysis_evidence(document, paper)
        if not batches:
            raise LiteratureInputError("原文没有足够证据可用于学术总结")
        result = self.ai.analyze_paper(
            owner_id,
            title=paper["title"],
            evidence_batches=batches,
            evidence_lookup=evidence_lookup,
        )
        method_overview, experiment_analysis = _analysis_detail_views(
            result["dimensions"]
        )
        figure_chains = (
            self._persist_figure_evidence_chains(document, evidence_lookup)
            if document is not None
            else []
        )
        analysis = {
            "paper_id": paper_id,
            "title": paper["title"],
            "dimensions": result["dimensions"],
            "dimension_order": [
                key for key, _label in PAPER_ANALYSIS_DIMENSIONS
            ],
            "evidence_count": len(evidence_lookup),
            "batch_count": len(batches),
            "request_count": result["request_count"],
            "provider": result["provider"],
            "model": result["model"],
            "prompt_version": result.get(
                "prompt_version",
                ANALYSIS_PROMPT_VERSION,
            ),
            "method_overview": method_overview,
            "experiment_analysis": experiment_analysis,
            "figure_evidence_chains": figure_chains,
            "generated_at": datetime.now().astimezone().isoformat(
                timespec="seconds"
            ),
            "grounding_policy": (
                "reported dimensions require a verbatim quote matching the "
                "referenced evidence block"
            ),
        }
        if document is not None:
            self.store.save_document_analysis(
                owner_id,
                paper_id,
                analysis,
                layout=document["layout"],
            )
        return {**analysis, "from_cache": False}

    def document_analysis(
        self,
        owner_id: str,
        paper_id: str,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        if self._find_paper(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        document = self.store.get_document(owner_id, paper_id)
        if document is None or not document.get("analysis"):
            return {
                "paper_id": paper_id,
                "available": False,
                "message": "尚未生成基于原文证据的学术总结。",
            }
        return {**document["analysis"], "available": True, "from_cache": True}

    def analyze_document_images_legacy(
        self,
        owner_id: str,
        paper_id: str,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        if not self.ai.is_vision_configured:
            raise LiteratureAIConfigurationError(
                detail={"component": "vision"}
            )
        if self._find_paper(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        document = self.store.get_document(owner_id, paper_id)
        if document is None:
            raise LiteratureInputError("该论文没有结构化图片")
        document["layout"]["image_filter"] = classify_document_images(
            document["layout"].get("pages", []),
            assets_by_id=document.get("assets") or {},
        )
        assets = document["assets"]
        all_blocks = [
            block
            for page in document["layout"].get("pages", [])
            for block in page.get("blocks", [])
        ]
        blocks = {
            block.get("asset_id"): block
            for block in all_blocks
            if block.get("asset_id")
        }
        for block in all_blocks:
            for cell_image in block.get("cell_images", []):
                blocks[cell_image["asset_id"]] = block
        described = 0
        for asset_id, asset in assets.items():
            if asset.get("kind") not in {"image", "equation"}:
                continue
            path = (self.store.path.parent / asset["relative_path"]).resolve()
            root = self.store.path.parent.resolve()
            if not path.is_relative_to(root) or not path.is_file():
                continue
            block = blocks.get(asset_id)
            if block is None:
                continue
            if not block.get(
                "visible_in_reading",
                not block.get("is_decorative"),
            ):
                continue
            caption_id = block.get("caption_block_id")
            caption = ""
            if caption_id:
                for candidate in all_blocks:
                    if candidate.get("block_id") == caption_id:
                        caption = str(candidate.get("text", ""))
                        break
            data_url = (
                f"data:{asset['mime_type']};base64,"
                + base64.b64encode(path.read_bytes()).decode("ascii")
            )
            result = self.ai.describe_document_image(
                owner_id,
                image_data_url=data_url,
                page_number=int(asset.get("page_number") or 1),
                caption=caption,
            )
            analysis_payload = {
                "description": result["description"],
                "visible_labels": result["visible_labels"],
                "uncertainty": result["uncertainty"],
                "evidence": (
                    f"原始图片 {asset_id}，第 {asset.get('page_number', 1)} 页"
                ),
            }
            if block.get("type") == "table":
                block.setdefault("cell_image_analysis", {})[
                    asset_id
                ] = analysis_payload
            else:
                block["ai_description"] = analysis_payload["description"]
                block["ai_visible_labels"] = analysis_payload["visible_labels"]
                block["ai_uncertainty"] = analysis_payload["uncertainty"]
                block["ai_evidence"] = analysis_payload["evidence"]
            described += 1
        if described:
            self.store.save_document_analysis(
                owner_id,
                paper_id,
                document.get("analysis") or {},
                layout=document["layout"],
            )
        return {
            "paper_id": paper_id,
            "described": described,
            "message": (
                f"已为 {described} 张原位图片生成描述并关联原始资源。"
                if described
                else "没有可分析的原始图片。"
            ),
        }

    @staticmethod
    def _document_image_records(
        document: dict[str, Any],
        *,
        paper_id: str,
    ) -> list[dict[str, Any]]:
        document["layout"]["image_filter"] = classify_document_images(
            document["layout"].get("pages", []),
            assets_by_id=document.get("assets") or {},
        )
        records: list[dict[str, Any]] = []
        for page in document["layout"].get("pages", []):
            for block in page.get("blocks", []):
                if block.get("type") == "image":
                    if not block.get("image_id"):
                        block["image_id"] = (
                            f"{paper_id}_p{page.get('page_number', 1)}_"
                            f"legacy_{block.get('asset_id') or block['block_id']}"
                        )
                    records.append(block)
                elif block.get("type") == "table":
                    for cell_image in block.get("cell_images", []):
                        if not cell_image.get("image_id"):
                            cell_image["image_id"] = (
                                f"{paper_id}_p{page.get('page_number', 1)}_"
                                f"legacy_{cell_image.get('asset_id')}"
                            )
                        records.append(cell_image)
        records.sort(
            key=lambda item: (
                int(item.get("page_number") or 1),
                int(item.get("reading_order") or 0),
                int(item.get("image_index") or 0),
            )
        )
        return records

    @staticmethod
    def _downscaled_image_data_url(
        path: Path,
        mime_type: str,
        *,
        max_dimension: int = 1800,
    ) -> str:
        from PIL import Image, ImageOps

        with Image.open(path) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail(
                (max_dimension, max_dimension),
                Image.Resampling.LANCZOS,
            )
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=88, optimize=True)
        return (
            "data:image/jpeg;base64,"
            + base64.b64encode(output.getvalue()).decode("ascii")
        )

    def _image_asset_path(
        self,
        document: dict[str, Any],
        record: dict[str, Any],
    ) -> tuple[Path, dict[str, Any]]:
        asset = document["assets"].get(record.get("asset_id", ""))
        if asset is None:
            raise LiteratureInputError("图片资源不存在")
        path = (self.store.path.parent / asset["relative_path"]).resolve()
        root = self.store.path.parent.resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise LiteratureInputError("图片资源路径无效")
        return path, asset

    def document_images(
        self,
        owner_id: str,
        paper_id: str,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        if self._find_paper(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        document = self.store.get_document(owner_id, paper_id)
        if document is None:
            return {
                "paper_id": paper_id,
                "items": [],
                "count": 0,
                "status": "unavailable",
            }
        records = self._document_image_records(
            document,
            paper_id=paper_id,
        )
        visible_records = [
            record
            for record in records
            if record.get("visible_in_reading", not record.get("is_decorative"))
        ]
        items = []
        for record in visible_records:
            item = {
                key: value
                for key, value in record.items()
                if key not in {"asset_path", "content"}
            }
            item["confidence"] = record.get("vision_confidence")
            items.append(item)
        counts: dict[str, int] = {}
        for item in items:
            status = str(item.get("vision_status") or "pending")
            counts[status] = counts.get(status, 0) + 1
        return {
            "paper_id": paper_id,
            "items": items,
            "count": len(items),
            "hidden_count": len(records) - len(items),
            "image_filter": document["layout"].get("image_filter") or {},
            "status_counts": counts,
        }

    def _queue_image_analysis(
        self,
        owner_id: str,
        paper_id: str,
        *,
        image_ids: list[str] | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        if not self.ai.is_vision_configured:
            raise LiteratureAIConfigurationError(
                detail={"component": "vision"}
            )
        document = self.store.get_document(owner_id, paper_id)
        if document is None:
            raise LiteratureInputError("该论文没有结构化图片")
        records = self._document_image_records(
            document,
            paper_id=paper_id,
        )
        selected_ids = set(image_ids or [])
        selected = [
            record
            for record in records
            if (
                record.get(
                    "visible_in_reading",
                    not record.get("is_decorative"),
                )
                and record.get("should_analyze_vision", True)
                and (not selected_ids or record.get("image_id") in selected_ids)
            )
        ]
        if not selected:
            return {
                "paper_id": paper_id,
                "status": "no_images",
                "queued": 0,
                "cached": 0,
                "images": [],
            }
        model_name = (
            self.ai.vision_model_name
            or self.ai.model_name
            or self.ai.vision_provider_name
        )
        mock_mode = self.ai.provider_name.startswith("virtual-preview")
        grouped: dict[str, list[dict[str, Any]]] = {}
        for record in selected:
            sha256 = str(record.get("content_sha256") or "")
            if not sha256:
                _path, asset = self._image_asset_path(document, record)
                sha256 = str(asset.get("content_sha256") or "")
            if not sha256:
                continue
            grouped.setdefault(sha256, []).append(record)
        cached_count = 0
        queued_count = 0
        for sha256, group in grouped.items():
            cache = None if force or mock_mode else self.store.get_image_vision_cache(
                owner_id,
                image_sha256=sha256,
                prompt_version=VISION_PROMPT_VERSION,
                model_name=model_name,
            )
            if cache is not None:
                cached_count += len(group)
                self._apply_image_vision_result(
                    owner_id,
                    paper_id,
                    image_sha256=sha256,
                    result=cache["analysis"],
                    from_cache=True,
                )
                continue
            for record in group:
                record["vision_status"] = "pending"
            key = (owner_id, sha256, model_name)
            with self._image_analysis_lock:
                current = self._image_analysis_futures.get(key)
                if current is not None and not current.done():
                    queued_count += len(group)
                    continue
                self._set_image_status(
                    owner_id,
                    paper_id,
                    image_sha256=sha256,
                    status="pending",
                )
                future = self._image_analysis_executor.submit(
                    self._run_image_vision,
                    owner_id,
                    paper_id,
                    sha256,
                    model_name,
                    force,
                    self.ai,
                )
                self._image_analysis_futures[key] = future
                future.add_done_callback(
                    lambda _future, task_key=key: self._forget_image_future(
                        task_key
                    )
                )
            queued_count += len(group)
        return {
            "paper_id": paper_id,
            "status": "queued" if queued_count else "completed",
            "queued": queued_count,
            "cached": cached_count,
            "total": len(selected),
            "message": (
                f"已排队 {queued_count} 张图片，缓存命中 {cached_count} 张。"
            ),
        }

    def _forget_image_future(self, key: tuple[str, str, str]) -> None:
        with self._image_analysis_lock:
            self._image_analysis_futures.pop(key, None)

    def _run_image_vision(
        self,
        owner_id: str,
        paper_id: str,
        image_sha256: str,
        model_name: str,
        force: bool,
        ai: LiteratureAI,
    ) -> None:
        try:
            mock_mode = ai.provider_name.startswith("virtual-preview")
            if not force and not mock_mode:
                cache = self.store.get_image_vision_cache(
                    owner_id,
                    image_sha256=image_sha256,
                    prompt_version=VISION_PROMPT_VERSION,
                    model_name=model_name,
                )
                if cache is not None:
                    self._apply_image_vision_result(
                        owner_id,
                        paper_id,
                        image_sha256=image_sha256,
                        result=cache["analysis"],
                        from_cache=True,
                    )
                    return
            document = self.store.get_document(owner_id, paper_id)
            if document is None:
                return
            records = self._document_image_records(
                document,
                paper_id=paper_id,
            )
            matches = [
                record
                for record in records
                if str(record.get("content_sha256") or "") == image_sha256
            ]
            if not matches:
                return
            self._set_image_status(
                owner_id,
                paper_id,
                image_sha256=image_sha256,
                status="running",
            )
            record = matches[0]
            path, asset = self._image_asset_path(document, record)
            image_ocr: dict[str, Any] = {}
            try:
                ocr_result = recognize_image_text(path.read_bytes())
                if ocr_result is not None:
                    image_ocr = {
                        "engine": str(ocr_result.get("engine") or ""),
                        "language": str(ocr_result.get("language") or ""),
                        "confidence": ocr_result.get("confidence"),
                        "confidence_available": bool(
                            ocr_result.get("confidence_available", False)
                        ),
                        "text": str(ocr_result.get("text") or "")[:8000],
                    }
            except Exception as exc:  # noqa: BLE001
                image_ocr = {
                    "engine": "",
                    "error_type": type(exc).__name__,
                    "text": "",
                }
            data_url = self._downscaled_image_data_url(
                path,
                str(asset.get("mime_type") or "image/png"),
            )
            result = ai.analyze_document_figure(
                owner_id,
                image_data_url=data_url,
                page_number=int(record.get("page_number") or 1),
                caption=str(record.get("caption") or ""),
                figure_number=str(record.get("figure_number") or ""),
                related_text=str(record.get("related_text") or ""),
                placement=str(record.get("placement") or "embedded"),
                local_ocr_text=str(image_ocr.get("text") or ""),
                ocr_metadata=image_ocr,
            )
            result["ocr"] = {
                key: value
                for key, value in image_ocr.items()
                if key != "text"
            }
            if not mock_mode and not result.get("mock"):
                self.store.save_image_vision_cache(
                    owner_id,
                    image_sha256=image_sha256,
                    prompt_version=VISION_PROMPT_VERSION,
                    model_name=result.get("model") or model_name,
                    analysis=result,
                    confidence=result.get("confidence"),
                )
            self._apply_image_vision_result(
                owner_id,
                paper_id,
                image_sha256=image_sha256,
                result=result,
                from_cache=False,
            )
        except Exception as exc:
            self._set_image_status(
                owner_id,
                paper_id,
                image_sha256=image_sha256,
                status="failed",
                error=str(getattr(exc, "message", None) or exc),
            )

    def _set_image_status(
        self,
        owner_id: str,
        paper_id: str,
        *,
        image_sha256: str,
        status: str,
        error: str = "",
    ) -> None:
        document = self.store.get_document(owner_id, paper_id)
        if document is None:
            return
        records = self._document_image_records(document, paper_id=paper_id)
        changed = False
        for record in records:
            if str(record.get("content_sha256") or "") != image_sha256:
                continue
            record["vision_status"] = status
            if status in {"pending", "running"}:
                record["vision_requested"] = True
            if error:
                record["vision_error"] = error[:1000]
            changed = True
        if changed:
            self.store.save_document_analysis(
                owner_id,
                paper_id,
                document.get("analysis") or {},
                layout=document["layout"],
            )

    def _apply_image_vision_result(
        self,
        owner_id: str,
        paper_id: str,
        *,
        image_sha256: str,
        result: dict[str, Any],
        from_cache: bool,
    ) -> None:
        document = self.store.get_document(owner_id, paper_id)
        if document is None:
            return
        records = self._document_image_records(document, paper_id=paper_id)
        changed = False
        for record in records:
            if str(record.get("content_sha256") or "") != image_sha256:
                continue
            is_mock = bool(result.get("mock"))
            record["vision_status"] = (
                "mock_completed" if is_mock else "completed"
            )
            record["vision_requested"] = True
            record["vision_is_mock"] = is_mock
            record["vision_analysis"] = result
            record["image_type"] = result.get("image_type", "")
            record["figure_focus"] = result.get("figure_focus", "")
            record["description"] = (
                result.get("narrative_description")
                or result.get("main_content", "")
            )
            record["vision_confidence"] = result.get("confidence")
            record["vision_model"] = result.get("model", "")
            record["vision_prompt_version"] = VISION_PROMPT_VERSION
            record["vision_from_cache"] = from_cache
            record["ai_description"] = (
                result.get("narrative_description")
                or result.get("main_content", "")
            )
            record["ai_visible_labels"] = list(
                dict.fromkeys(
                    [
                        *(result.get("visible_labels") or []),
                        *(result.get("visible_text") or []),
                    ]
                )
            )
            record["ai_uncertainty"] = "；".join(
                [
                    *(result.get("unreadable") or []),
                    *(result.get("inference_notes") or []),
                ]
            )
            record["ai_evidence"] = (
                f"原始图片 {record.get('image_id')}，"
                f"第 {record.get('page_number', 1)} 页"
            )
            changed = True
        if changed:
            self.store.save_document_analysis(
                owner_id,
                paper_id,
                {},
                layout=document["layout"],
            )

    def analyze_document_image(
        self,
        owner_id: str,
        paper_id: str,
        image_id: str,
        *,
        force: bool = False,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        document = self.store.get_document(owner_id, paper_id)
        if document is None:
            raise LiteratureInputError("该论文没有结构化图片")
        records = self._document_image_records(document, paper_id=paper_id)
        record = next(
            (
                item
                for item in records
                if item.get("image_id") == image_id
            ),
            None,
        )
        if record is None:
            raise LiteratureInputError("图片不存在")
        return self._queue_image_analysis(
            owner_id,
            paper_id,
            image_ids=[image_id],
            force=force,
        )

    def analyze_document_images(
        self,
        owner_id: str,
        paper_id: str,
        *,
        force: bool = False,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        if self._find_paper(owner_id, paper_id) is None:
            raise LiteraturePaperNotFoundError()
        return self._queue_image_analysis(
            owner_id,
            paper_id,
            force=force,
        )

    def resume_document_image_analysis(
        self,
        owner_id: str,
        paper_id: str,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        document = self.store.get_document(owner_id, paper_id)
        if document is None:
            raise LiteratureInputError("该论文没有结构化图片")
        records = self._document_image_records(document, paper_id=paper_id)
        image_ids = [
            str(record["image_id"])
            for record in records
            if record.get("vision_requested")
            and record.get("vision_status") in {"pending", "running"}
        ]
        if not image_ids:
            return {
                "paper_id": paper_id,
                "status": "idle",
                "queued": 0,
            }
        return self._queue_image_analysis(
            owner_id,
            paper_id,
            image_ids=image_ids,
            force=False,
        )

    def import_local_paper(
        self,
        owner_id: str,
        *,
        filename: str,
        content_base64: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        details = metadata or {}
        try:
            content = base64.b64decode(content_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise LiteratureInputError("本地论文内容编码无效") from exc
        extracted = extract_local_paper(filename, content)
        analysis = build_local_analysis(
            extracted.text,
            provided=details,
            layout=extracted.layout,
        )
        title = str(details.get("title") or extracted.title).strip()[:300]
        if not title:
            raise LiteratureInputError("论文标题不能为空")
        authors = [
            str(value).strip()
            for value in details.get("authors", [])
            if str(value).strip()
        ][:30]
        tags = _clean_tags(details.get("tags"))
        domain = str(details.get("domain", "")).strip() or (
            " · ".join(tags) if tags else "待归类"
        )
        extension = str(details.get("extension", "")).strip() or (
            f"当前归入“{domain}”；原文未标注延伸方向，可通过相关文献对照补充。"
        )
        source_url = str(details.get("source_url", "")).strip()
        doi = str(details.get("doi", "")).strip()
        if doi and not source_url:
            source_url = (
                "https://doi.org/"
                + doi.removeprefix("https://doi.org/").removeprefix("doi:")
            )
        if source_url and not re.match(r"^https?://", source_url, flags=re.IGNORECASE):
            raise LiteratureInputError("论文来源链接必须使用 http 或 https")
        source_note = (
            f"本地导入 · {extracted.file_type.upper()} · "
            f"{extracted.page_count} 页 · {extracted.file_size:,} bytes"
        )
        content_hash = hashlib.sha256(content).hexdigest()
        paper = self.store.create_local_paper(
            owner_id,
            {
                "title": title,
                "authors": authors,
                "year": details.get("year"),
                "venue": str(details.get("venue", "")).strip()[:200],
                "citations": 0,
                "abstract": analysis["abstract"],
                "tags": tags,
                "method": analysis["method"],
                "evidence": analysis["evidence"],
                "limitation": analysis["limitation"],
                "domain": domain[:300],
                "extension": extension[:500],
                "full_text": extracted.text,
                "page_count": extracted.page_count,
                "file_name": filename[:260],
                "file_type": extracted.file_type,
                "file_size": extracted.file_size,
                "source_url": source_url,
                "source_status": "verified_local_url" if source_url else "local_file",
                "source_note": source_note,
                "content_sha256": content_hash,
                "doi": doi,
            },
        )
        duplicate = bool(paper.pop("duplicate", False))
        existing_document = self.store.get_document(
            owner_id,
            paper["paper_id"],
        )
        if (
            not duplicate
            or existing_document is None
            or str(paper.get("content_sha256") or "") != content_hash
        ):
            self._persist_document(
                owner_id,
                paper["paper_id"],
                filename=filename,
                content=content,
                extracted=extracted,
            )
        self.store.update_local_paper_content(
            owner_id,
            paper["paper_id"],
            {
                "full_text": extracted.text,
                "page_count": extracted.page_count,
                "abstract": analysis["abstract"],
                "method": analysis["method"],
                "evidence": analysis["evidence"],
                "limitation": analysis["limitation"],
                "file_name": filename[:260],
                "file_type": extracted.file_type,
                "file_size": extracted.file_size,
                "source_url": source_url,
                "source_status": (
                    "verified_local_url" if source_url else "local_file"
                ),
                "source_note": source_note,
                "doi": doi,
                "content_sha256": content_hash,
            },
        )
        refreshed = self.store.get_local_paper(
            owner_id,
            paper_id=paper["paper_id"],
            include_full_text=True,
        )
        if refreshed is not None:
            paper = refreshed
        paper["saved"] = True
        paper["note_count"] = 0
        return {
            "status": "duplicate" if duplicate else "created",
            "message": (
                "这篇论文已在当前用户的文献库中，未重复创建。"
                if duplicate
                else "本地论文已导入，可以开始阅读。"
            ),
            "duplicate": duplicate,
            "paper": paper,
        }

    def related(
        self,
        owner_id: str,
        paper_id: str,
        *,
        limit: int = 5,
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        source = self._find_paper(owner_id, paper_id)
        if source is None:
            raise LiteraturePaperNotFoundError()
        source_tags = {tag.casefold() for tag in source.get("tags", [])}
        source_domain_tokens = _tokens(source.get("domain", ""))
        source_tokens = _tokens(
            " ".join(
                [
                    source.get("title", ""),
                    source.get("abstract", ""),
                    source.get("method", ""),
                    source.get("domain", ""),
                    " ".join(source.get("tags", [])),
                ]
            )
        )
        ranked: list[dict[str, Any]] = []
        for candidate in self._all_papers(owner_id):
            if candidate["paper_id"] == paper_id:
                continue
            candidate_tags = {
                tag.casefold() for tag in candidate.get("tags", [])
            }
            candidate_domain_tokens = _tokens(candidate.get("domain", ""))
            candidate_tokens = _tokens(
                " ".join(
                    [
                        candidate.get("title", ""),
                        candidate.get("abstract", ""),
                        candidate.get("method", ""),
                        candidate.get("domain", ""),
                        " ".join(candidate.get("tags", [])),
                    ]
                )
            )
            shared_tags = sorted(source_tags & candidate_tags)
            shared_domain = source_domain_tokens & candidate_domain_tokens
            shared_tokens = source_tokens & candidate_tokens
            score = (
                len(shared_tags) * 4.0
                + len(shared_domain) * 2.0
                + min(5.0, len(shared_tokens) / 4.0)
            )
            if candidate.get("venue") == source.get("venue"):
                score += 0.5
            if score <= 0:
                continue
            if shared_tags:
                relation = f"共享主题：{'、'.join(shared_tags[:3])}"
            elif shared_domain:
                relation = f"同属研究方向：{'、'.join(sorted(shared_domain)[:3])}"
            else:
                relation = "标题、摘要或方法存在主题关联"
            ranked.append(
                {
                    "paper_id": candidate["paper_id"],
                    "title": candidate["title"],
                    "authors": candidate.get("authors", []),
                    "year": candidate.get("year"),
                    "venue": candidate.get("venue", ""),
                    "tags": candidate.get("tags", []),
                    "domain": candidate.get("domain", ""),
                    "source_url": candidate.get("source_url", ""),
                    "source_status": candidate.get("source_status", "local_file"),
                    "is_local": bool(candidate.get("is_local")),
                    "relation": relation,
                    "confidence": round(min(0.96, 0.45 + score / 10), 2),
                    "_score": score,
                }
            )
        ranked.sort(
            key=lambda item: (item["confidence"], item["_score"]),
            reverse=True,
        )
        found = ranked[:12]
        for item in found:
            item.pop("_score", None)
        ai_status = "not_configured"
        ai_message = "使用本地主题、领域和方法相似度推荐。"
        final_items = found[:limit]
        if found and self.ai.is_configured:
            try:
                ai_choices = self.ai.rank_related_papers(
                    owner_id,
                    source=source,
                    candidates=found,
                    limit=limit,
                )
                by_id = {item["paper_id"]: item for item in found}
                reranked = []
                for choice in ai_choices:
                    candidate = by_id.get(choice["paper_id"])
                    if candidate is None:
                        continue
                    reranked.append(
                        {
                            **candidate,
                            "relation": choice["relation"] or candidate["relation"],
                            "confidence": choice["confidence"],
                        }
                    )
                if reranked:
                    seen = {item["paper_id"] for item in reranked}
                    reranked.extend(
                        item
                        for item in found
                        if item["paper_id"] not in seen
                    )
                    final_items = reranked
                    final_items = final_items[:limit]
                    ai_status = "reranked"
                    ai_message = (
                        "AI 仅在现有候选文献中解释关联和排序，未新增文献。"
                    )
            except LiteratureError as exc:
                ai_status = "fallback"
                ai_message = f"AI 关联分析不可用，已回退到本地排序：{exc.message}"
        return {
            "paper_id": paper_id,
            "paper_limitation": source.get("limitation", ""),
            "items": final_items,
            "count": len(final_items),
            "ai_status": ai_status,
            "message": ai_message,
        }

    def delete_local_paper(self, owner_id: str, paper_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        local = self.store.get_local_paper(
            owner_id,
            paper_id=paper_id,
            include_full_text=False,
        )
        if local is None:
            raise LiteraturePaperNotFoundError("只能删除当前用户导入的本地论文")
        deleted = self.store.delete_local_paper(owner_id, paper_id)
        if deleted:
            directory = self._document_directory(owner_id, paper_id).resolve()
            root = self._literature_files_root().resolve()
            if directory.is_relative_to(root) and directory.is_dir():
                shutil.rmtree(directory)
        return {
            "paper_id": paper_id,
            "deleted": deleted,
            "message": "本地论文及相关笔记、翻译已删除。",
        }

    def review(self, owner_id: str) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        saved = self.saved(owner_id)["items"]
        notes = self.store.list_notes(owner_id)
        notes_by_paper: dict[str, list[dict[str, Any]]] = {}
        for note in notes:
            notes_by_paper.setdefault(note["paper_id"], []).append(note)

        rows = []
        gaps: list[str] = []
        if len(saved) < 2:
            gaps.append("已收藏论文不足 2 篇，暂时无法横向比较。")
        for paper in saved:
            paper_notes = notes_by_paper.get(paper["paper_id"], [])
            sections = {note["section"] for note in paper_notes}
            for section, label in (
                ("method", "研究方法"),
                ("evidence", "证据"),
                ("limitation", "局限"),
            ):
                if section not in sections:
                    gaps.append(f"《{paper['title']}》尚未记录{label}笔记。")
            latest = max(
                [
                    paper.get("saved_at", ""),
                    *[note["updated_at"] for note in paper_notes],
                ]
            )
            rows.append(
                {
                    "paper_id": paper["paper_id"],
                    "title": paper.get("title", ""),
                    "year": paper.get("year"),
                    "published_at": paper.get("published_at"),
                    "venue": paper.get("venue", ""),
                    "source_url": paper.get("source_url", paper.get("url", "")),
                    "source_status": paper.get("source_status", ""),
                    "source_note": paper.get("source_note", ""),
                    "method": paper.get("method", ""),
                    "evidence": paper.get("evidence", ""),
                    "limitation": paper.get("limitation", ""),
                    "notes": paper_notes,
                    "note_count": len(paper_notes),
                    "updated_at": latest,
                }
            )
        if not gaps:
            gaps.append("当前维度已覆盖，仍需回到原文核对研究结论的适用边界。")
        row_note_count = sum(row["note_count"] for row in rows)
        generated_at = max((row["updated_at"] for row in rows), default=None)
        return {
            "title": "已收藏文献的证据矩阵",
            "columns": ["method", "evidence", "limitation", "source"],
            "rows": rows,
            "gaps": gaps[:12],
            "source_count": len(saved),
            "note_count": row_note_count,
            "generated_at": generated_at,
        }

    def evidence(self, owner_id: str) -> dict[str, Any]:
        """Return only the summary CYQ needs for project evidence chains."""
        owner_id = _owner_id(owner_id)
        saved = self.saved(owner_id)["items"]
        notes = self.store.list_notes(owner_id)
        paper_map = {
            paper["paper_id"]: paper
            for paper in self._all_papers(owner_id)
        }
        items: list[dict[str, Any]] = []
        for paper in saved:
            items.append(
                {
                    "id": paper["paper_id"],
                    "title": paper["title"],
                    "source": paper["source_url"],
                    "kind": "paper",
                    "created_at": paper["saved_at"][:10],
                }
            )
        for note in notes:
            paper = paper_map.get(note["paper_id"]) or get_paper(note["paper_id"])
            if paper is None:
                continue
            items.append(
                {
                    "id": note["note_id"],
                    "title": f"{paper['title']} · 阅读笔记",
                    "source": note["source_url"],
                    "kind": "paper_note",
                    "created_at": note["created_at"][:10],
                }
            )
        return {
            "papers": len(saved),
            "notes": len(notes),
            "items": items,
            "evidence": items,
        }

    def import_legacy_state(
        self,
        owner_id: str,
        *,
        saved_papers: set[str] | list[str],
        notes: list[dict[str, Any]],
    ) -> dict[str, Any]:
        owner_id = _owner_id(owner_id)
        imported = self.store.import_legacy_state(
            owner_id,
            saved_papers=saved_papers,
            notes=notes,
        )
        return {
            "imported": imported,
            "message": (
                "已迁移匿名体验中的文献收藏和笔记。"
                if imported
                else "已迁移过匿名体验文献状态，本次未覆盖现有数据。"
            ),
        }
