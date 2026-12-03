"""Formal literature API.

Legacy ``/api/v1/demo/literature/*`` routes remain untouched for compatibility.
This module is intentionally independent so the shared app assembly can include
it after the collaboration-base contract is approved.
"""

from __future__ import annotations

from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.config import get_settings
from app.desktop.resource_urls import sign_runtime_resource
from app.deps import get_container
from app.literature.model_client import (
    build_literature_ai_from_credentials,
)
from app.literature.service import LiteratureService


router = APIRouter(prefix="/literature", tags=["Literature"])


def get_literature_service(
    user: AuthUser = Depends(get_current_user),
) -> LiteratureService:
    owner = user.student_id or user.user_id
    service = get_container().literature
    credentials = get_container().learning.credentials(owner)
    if credentials:
        service.reconfigure_ai(
            build_literature_ai_from_credentials(get_settings(), credentials)
        )
    else:
        service.reconfigure_ai(build_literature_ai_from_credentials(get_settings(), {}))
    return service


def _owner_id(user: AuthUser) -> str:
    return user.student_id or user.user_id


def _signed_literature_payload(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: (
                sign_runtime_resource(item)
                if isinstance(item, str)
                and key.endswith("url")
                and item.startswith("/api/v1/literature/")
                else _signed_literature_payload(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_signed_literature_payload(item) for item in value]
    return value


def _pdf_partial_response(
    request: Request,
    content: bytes,
    *,
    file_name: str,
    mime_type: str,
) -> Response:
    total = len(content)
    disposition = f"inline; filename*=UTF-8''{quote(file_name, safe='')}"
    headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, max-age=300",
        "Content-Disposition": disposition,
        "X-Content-Type-Options": "nosniff",
    }
    range_header = request.headers.get("range", "").strip()
    if not range_header.startswith("bytes="):
        return Response(
            content=content,
            media_type=mime_type,
            headers={**headers, "Content-Length": str(total)},
        )
    try:
        interval = range_header.removeprefix("bytes=").split(",", 1)[0]
        start_text, end_text = interval.split("-", 1)
        if start_text:
            start = max(0, int(start_text))
            end = min(total - 1, int(end_text)) if end_text else total - 1
        else:
            suffix_length = max(1, int(end_text))
            start = max(0, total - suffix_length)
            end = total - 1
        if start > end or start >= total:
            raise ValueError("invalid range")
    except (TypeError, ValueError):
        return Response(
            status_code=416,
            headers={**headers, "Content-Range": f"bytes */{total}"},
        )
    partial = content[start : end + 1]
    return Response(
        content=partial,
        status_code=206,
        media_type=mime_type,
        headers={
            **headers,
            "Content-Length": str(len(partial)),
            "Content-Range": f"bytes {start}-{end}/{total}",
        },
    )


class SavePaperRequest(BaseModel):
    paper_id: str = Field(min_length=1, max_length=80)


class LiteratureNoteRequest(BaseModel):
    paper_id: str = Field(min_length=1, max_length=80)
    content: str = Field(min_length=1, max_length=4000)
    section: Literal["question", "method", "evidence", "limitation"] = "method"


class LiteratureTranslationRequest(BaseModel):
    paper_id: str = Field(min_length=1, max_length=80)
    source_text: str = Field(min_length=1, max_length=120_000)
    scope: Literal["full_text", "selection"] = "full_text"
    target_language: Literal["zh-CN", "en"] = "zh-CN"
    force: bool = False


class OCRRetryRequest(BaseModel):
    page_numbers: list[int] = Field(default_factory=list, max_length=300)


class PageReparseRequest(BaseModel):
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)


class DocumentAnalysisRequest(BaseModel):
    force: bool = False


class ImageAnalysisRequest(BaseModel):
    force: bool = False


class NormalizedPoint(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


class NormalizedRect(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)


class PdfAnnotationCreateRequest(BaseModel):
    annotation_id: str | None = Field(
        default=None,
        min_length=8,
        max_length=80,
        pattern=r"^[A-Za-z0-9_-]+$",
    )
    annotation_type: Literal["highlight", "marker"]
    page_number: int = Field(ge=1, le=10_000)
    color: str = Field(pattern=r"^[a-z]+$", max_length=20)
    stroke_width: float = Field(default=2, ge=0.5, le=24)
    rects: list[NormalizedRect] = Field(default_factory=list, max_length=500)
    path: list[NormalizedPoint] = Field(
        default_factory=list,
        max_length=5000,
    )
    selected_text: str = Field(default="", max_length=5000)
    coordinate_space: Literal["pdf_page", "continuous_flow"] = "pdf_page"
    anchor: dict[str, Any] = Field(default_factory=dict)


class LiteratureLookupRequest(BaseModel):
    paper_id: str = Field(min_length=1, max_length=80)
    selected_text: str = Field(min_length=1, max_length=160)
    context: str = Field(default="", max_length=3000)
    target_language: Literal["zh-CN", "en"] = "zh-CN"


class LocalPaperImportRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=260)
    content_base64: str = Field(min_length=1, max_length=28_000_000)
    title: str = Field(default="", max_length=300)
    authors: list[str] = Field(default_factory=list, max_length=30)
    year: int | None = Field(default=None, ge=1800, le=2100)
    venue: str = Field(default="", max_length=200)
    tags: list[str] = Field(default_factory=list, max_length=12)
    domain: str = Field(default="", max_length=300)
    extension: str = Field(default="", max_length=500)
    source_url: str = Field(default="", max_length=1000)
    doi: str = Field(default="", max_length=500)
    abstract: str = Field(default="", max_length=4000)
    method: str = Field(default="", max_length=4000)
    evidence: str = Field(default="", max_length=4000)
    limitation: str = Field(default="", max_length=4000)


class ExternalPaperSaveRequest(BaseModel):
    provider: Literal["openalex", "crossref"]
    external_id: str = Field(min_length=1, max_length=500)
    title: str = Field(min_length=1, max_length=300)
    authors: list[str] = Field(default_factory=list, max_length=30)
    year: int | None = Field(default=None, ge=1800, le=2100)
    venue: str = Field(default="", max_length=200)
    citations: int = Field(default=0, ge=0)
    abstract: str = Field(default="", max_length=8000)
    tags: list[str] = Field(default_factory=list, max_length=12)
    domain: str = Field(default="", max_length=300)
    extension: str = Field(default="", max_length=500)
    source_url: str = Field(min_length=1, max_length=1000)
    doi: str = Field(default="", max_length=500)


class HighlightCreateRequest(BaseModel):
    quote: str = Field(min_length=1, max_length=2000)
    start_offset: int | None = Field(default=None, ge=0)
    end_offset: int | None = Field(default=None, ge=1)
    color: Literal["yellow", "green", "blue", "pink"] = "yellow"
    note: str = Field(default="", max_length=2000)


class HighlightUpdateRequest(BaseModel):
    color: Literal["yellow", "green", "blue", "pink"] | None = None
    note: str | None = Field(default=None, max_length=2000)


class ReadingProgressRequest(BaseModel):
    position_percent: float = Field(ge=0, le=100)
    anchor_text: str = Field(default="", max_length=500)


class ScreeningRequest(BaseModel):
    status: Literal["pending", "included", "excluded", "full_text"]
    reason: str = Field(default="", max_length=2000)


class CollectionCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)


class CollectionPaperRequest(BaseModel):
    paper_id: str = Field(min_length=1, max_length=100)


class CSLImportRequest(BaseModel):
    items: list[dict] = Field(min_length=1, max_length=500)


@router.get("/bootstrap")
def bootstrap(
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.bootstrap(_owner_id(user))


@router.get("/capabilities")
def literature_capabilities(
    _user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return {
        "status": "ok",
        "capabilities": service.capabilities(),
    }


@router.get("/data-health", summary="文献数据库与资源健康状态")
def literature_data_health(
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.data_health(_owner_id(user))


@router.get("/export/workspace", summary="导出完整文献工作区")
def export_literature_workspace(
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.export_workspace(_owner_id(user))


@router.get("/ocr/health", summary="OCR 引擎与模型健康状态")
def literature_ocr_health(
    _user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.capabilities()["pdf_ocr"]["health"]


@router.get("/search")
def search_literature(
    q: str = Query(default="", max_length=100),
    year: int | None = Query(default=None, ge=1900, le=2100),
    tag: str | None = Query(default=None, max_length=40),
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.search(_owner_id(user), q, year=year, tag=tag)


@router.get("/search/external")
def search_external_literature(
    q: str = Query(min_length=2, max_length=200),
    provider: Literal["openalex", "crossref"] = "openalex",
    limit: int = Query(default=20, ge=1, le=50),
    year: int | None = Query(default=None, ge=1800, le=2100),
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.search_external(
        _owner_id(user),
        provider=provider,
        q=q,
        limit=limit,
        year=year,
    )


@router.post("/external/save")
def save_external_literature(
    payload: ExternalPaperSaveRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.save_external_paper(
        _owner_id(user),
        payload.model_dump(),
    )


@router.get("/papers/{paper_id}")
def get_paper(
    paper_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return _signed_literature_payload(service.paper(_owner_id(user), paper_id))


@router.get("/papers/{paper_id}/document")
def get_paper_document(
    paper_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return _signed_literature_payload(service.document(_owner_id(user), paper_id))


@router.get("/papers/{paper_id}/original")
def get_paper_original_file(
    paper_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> FileResponse:
    path, mime_type, filename = service.document_file(
        _owner_id(user),
        paper_id,
    )
    return FileResponse(
        path,
        media_type=mime_type,
        filename=filename,
        content_disposition_type="inline",
    )


@router.get("/papers/{paper_id}/file")
def read_paper_pdf_compat(
    paper_id: str,
    request: Request,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> Response:
    source_file = service.paper_file(_owner_id(user), paper_id)
    return _pdf_partial_response(
        request,
        source_file["content"],
        file_name=source_file["file_name"],
        mime_type=source_file["mime_type"],
    )


@router.get("/papers/{paper_id}/pages/{page_number}")
def read_paper_page_image(
    paper_id: str,
    page_number: int,
    width: int = Query(default=1200, ge=480, le=2000),
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> Response:
    rendered = service.paper_page_image(
        _owner_id(user),
        paper_id,
        page_number=page_number,
        width=width,
    )
    return Response(
        content=rendered["content"],
        media_type=rendered["mime_type"],
        headers={
            "Cache-Control": "private, max-age=86400",
            "Content-Length": str(len(rendered["content"])),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/papers/{paper_id}/assets/{asset_id}")
def get_paper_asset(
    paper_id: str,
    asset_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> FileResponse:
    path, mime_type, filename = service.document_file(
        _owner_id(user),
        paper_id,
        asset_id=asset_id,
    )
    return FileResponse(
        path,
        media_type=mime_type,
        filename=filename,
        content_disposition_type="inline",
    )


@router.post("/papers/{paper_id}/ocr/retry")
def retry_paper_ocr(
    paper_id: str,
    payload: OCRRetryRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.refresh_document_ocr(
        _owner_id(user),
        paper_id,
        page_numbers=payload.page_numbers,
    )


@router.post("/papers/{paper_id}/pages/{page_number}/reparse")
def reparse_literature_page(
    paper_id: str,
    page_number: int,
    payload: PageReparseRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.reparse_document_page(
        _owner_id(user),
        paper_id,
        page_number=page_number,
        bbox=payload.bbox,
    )


@router.post("/papers/{paper_id}/analysis")
def analyze_paper_document(
    paper_id: str,
    payload: DocumentAnalysisRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.analyze_document(
        _owner_id(user),
        paper_id,
        force=payload.force,
    )


@router.get("/papers/{paper_id}/analysis")
def get_paper_document_analysis(
    paper_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.document_analysis(_owner_id(user), paper_id)


@router.post("/papers/{paper_id}/images/analyze")
def analyze_paper_document_images(
    paper_id: str,
    payload: ImageAnalysisRequest | None = None,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.analyze_document_images(
        _owner_id(user),
        paper_id,
        force=bool(payload and payload.force),
    )


@router.get("/papers/{paper_id}/images")
def list_paper_document_images(
    paper_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.document_images(_owner_id(user), paper_id)


@router.get("/papers/{paper_id}/annotations")
def list_paper_annotations(
    paper_id: str,
    page_number: int | None = Query(default=None, ge=1),
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.pdf_annotations(
        _owner_id(user),
        paper_id,
        page_number=page_number,
    )


@router.post("/papers/{paper_id}/annotations")
def create_paper_annotation(
    paper_id: str,
    payload: PdfAnnotationCreateRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.create_pdf_annotation(
        _owner_id(user),
        paper_id,
        annotation_type=payload.annotation_type,
        page_number=payload.page_number,
        color=payload.color,
        stroke_width=payload.stroke_width,
        rects=[item.model_dump() for item in payload.rects],
        path=[item.model_dump() for item in payload.path],
        selected_text=payload.selected_text,
        annotation_id=payload.annotation_id,
        coordinate_space=payload.coordinate_space,
        anchor=payload.anchor,
    )


@router.get("/papers/{paper_id}/annotations/export")
def export_paper_annotation_data(
    paper_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.export_pdf_annotations(_owner_id(user), paper_id)


@router.get("/papers/{paper_id}/annotations/export.pdf")
def export_paper_annotated_pdf(
    paper_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> Response:
    content, filename = service.annotated_pdf(
        _owner_id(user),
        paper_id,
    )
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f"attachment; filename*=UTF-8''{quote(filename)}"
            ),
            "Cache-Control": "no-store",
            "Content-Length": str(len(content)),
        },
    )


@router.delete("/papers/{paper_id}/annotations/{annotation_id}")
def delete_paper_annotation(
    paper_id: str,
    annotation_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.delete_pdf_annotation(
        _owner_id(user),
        paper_id,
        annotation_id,
    )


@router.delete("/papers/{paper_id}/annotations")
def clear_paper_annotations(
    paper_id: str,
    page_number: int | None = Query(default=None, ge=1),
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.clear_pdf_annotations(
        _owner_id(user),
        paper_id,
        page_number=page_number,
    )


@router.post("/papers/{paper_id}/images/resume")
def resume_paper_document_images(
    paper_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.resume_document_image_analysis(_owner_id(user), paper_id)


@router.post("/papers/{paper_id}/images/{image_id}/analyze")
def analyze_single_paper_image(
    paper_id: str,
    image_id: str,
    payload: ImageAnalysisRequest | None = None,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.analyze_document_image(
        _owner_id(user),
        paper_id,
        image_id,
        force=bool(payload and payload.force),
    )


@router.post("/papers/import")
def import_local_paper(
    payload: LocalPaperImportRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    metadata = payload.model_dump(exclude={"filename", "content_base64"})
    return service.import_local_paper(
        _owner_id(user),
        filename=payload.filename,
        content_base64=payload.content_base64,
        metadata=metadata,
    )


@router.get("/papers/{paper_id}/related")
def related_papers(
    paper_id: str,
    limit: int = Query(default=5, ge=1, le=10),
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.related(_owner_id(user), paper_id, limit=limit)


@router.get("/papers/{paper_id}/highlights")
def list_paper_highlights(
    paper_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.highlights(_owner_id(user), paper_id)


@router.post("/papers/{paper_id}/highlights")
def add_paper_highlight(
    paper_id: str,
    payload: HighlightCreateRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.add_highlight(
        _owner_id(user),
        paper_id=paper_id,
        quote=payload.quote,
        start_offset=payload.start_offset,
        end_offset=payload.end_offset,
        color=payload.color,
        note=payload.note,
    )


@router.patch("/highlights/{highlight_id}")
def update_paper_highlight(
    highlight_id: str,
    payload: HighlightUpdateRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.update_highlight(
        _owner_id(user),
        highlight_id,
        color=payload.color,
        note=payload.note,
    )


@router.delete("/highlights/{highlight_id}")
def delete_paper_highlight(
    highlight_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.delete_highlight(_owner_id(user), highlight_id)


@router.put("/papers/{paper_id}/progress")
def save_paper_reading_progress(
    paper_id: str,
    payload: ReadingProgressRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.save_reading_progress(
        _owner_id(user),
        paper_id=paper_id,
        position_percent=payload.position_percent,
        anchor_text=payload.anchor_text,
    )


@router.get("/papers/{paper_id}/citation")
def export_paper_citation(
    paper_id: str,
    format: Literal["bibtex", "ris"] = "bibtex",
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.citation(
        _owner_id(user),
        paper_id,
        fmt=format,
    )


@router.get("/screening")
def screening_summary(
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.screening_summary(_owner_id(user))


@router.put("/papers/{paper_id}/screening")
def set_paper_screening(
    paper_id: str,
    payload: ScreeningRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.set_screening(
        _owner_id(user),
        paper_id=paper_id,
        status=payload.status,
        reason=payload.reason,
    )


@router.get("/collections")
def list_literature_collections(
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.collections(_owner_id(user))


@router.post("/collections")
def create_literature_collection(
    payload: CollectionCreateRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.create_collection(
        _owner_id(user),
        name=payload.name,
        description=payload.description,
    )


@router.delete("/collections/{collection_id}")
def delete_literature_collection(
    collection_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.delete_collection(_owner_id(user), collection_id)


@router.post("/collections/{collection_id}/items")
def add_collection_paper(
    collection_id: str,
    payload: CollectionPaperRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.add_to_collection(
        _owner_id(user),
        collection_id,
        payload.paper_id,
    )


@router.delete("/collections/{collection_id}/items/{paper_id}")
def remove_collection_paper(
    collection_id: str,
    paper_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.remove_from_collection(
        _owner_id(user),
        collection_id,
        paper_id,
    )


@router.get("/export/csl-json")
def export_csl_json(
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> list[dict]:
    return service.export_csl_json(_owner_id(user))


@router.post("/import/csl-json")
def import_csl_json(
    payload: CSLImportRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.import_csl_json(_owner_id(user), payload.items)


@router.get("/papers/{paper_id}/citation-graph")
def paper_citation_graph(
    paper_id: str,
    direction: Literal["references", "citations"] = "references",
    limit: int = Query(default=10, ge=1, le=30),
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.citation_graph(
        _owner_id(user),
        paper_id,
        direction=direction,
        limit=limit,
    )


@router.get("/papers/{paper_id}/verification")
def verify_paper_identifier(
    paper_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.verify_identifier(_owner_id(user), paper_id)


@router.post("/review/outline")
def build_review_outline(
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.review_outline(_owner_id(user))


@router.delete("/papers/{paper_id}")
def delete_local_paper(
    paper_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.delete_local_paper(_owner_id(user), paper_id)


@router.post("/save")
def toggle_saved_paper(
    payload: SavePaperRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.toggle_saved(_owner_id(user), payload.paper_id)


@router.delete("/saved/{paper_id}")
def remove_saved_paper(
    paper_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.remove_saved(_owner_id(user), paper_id)


@router.get("/saved")
def list_saved_papers(
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.saved(_owner_id(user))


@router.post("/notes")
def add_note(
    payload: LiteratureNoteRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.add_note(
        _owner_id(user),
        paper_id=payload.paper_id,
        content=payload.content,
        section=payload.section,
    )


@router.get("/notes")
def list_notes(
    paper_id: str | None = Query(default=None, max_length=80),
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.notes(_owner_id(user), paper_id=paper_id)


@router.delete("/notes/{note_id}")
def delete_note(
    note_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.delete_note(_owner_id(user), note_id)


@router.post("/translate")
def translate_literature(
    payload: LiteratureTranslationRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.translate(
        _owner_id(user),
        paper_id=payload.paper_id,
        source_text=payload.source_text,
        scope=payload.scope,
        target_language=payload.target_language,
        force=payload.force,
    )


@router.post("/translation-jobs", status_code=202)
def start_literature_translation_job(
    payload: LiteratureTranslationRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.start_translation_job(
        _owner_id(user),
        paper_id=payload.paper_id,
        source_text=payload.source_text,
        scope=payload.scope,
        target_language=payload.target_language,
        force=payload.force,
    )


@router.get("/translation-jobs")
def latest_literature_translation_job(
    paper_id: str = Query(min_length=1, max_length=80),
    scope: Literal["full_text", "selection"] = "full_text",
    target_language: Literal["zh-CN", "en"] = "zh-CN",
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.latest_translation_job(
        _owner_id(user),
        paper_id=paper_id,
        scope=scope,
        target_language=target_language,
    )


@router.get("/translation-jobs/resume")
def resume_literature_translation_job(
    paper_id: str = Query(min_length=1, max_length=80),
    job_id: str | None = Query(default=None, max_length=80),
    request_key: str | None = Query(default=None, max_length=128),
    scope: Literal["full_text", "selection"] = "full_text",
    target_language: Literal["zh-CN", "en"] = "zh-CN",
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.resume_translation_job(
        _owner_id(user),
        paper_id=paper_id,
        job_id=job_id,
        request_key=request_key,
        scope=scope,
        target_language=target_language,
    )


@router.get("/translation-jobs/{job_id}")
def get_literature_translation_job(
    job_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.translation_job(_owner_id(user), job_id)


@router.get("/translation-jobs/{job_id}/result")
def get_literature_translation_result(
    job_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.translation_result(_owner_id(user), job_id)


@router.post("/translation-jobs/{job_id}/retry", status_code=202)
def retry_literature_translation_job(
    job_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.retry_translation_job(_owner_id(user), job_id)


@router.post("/translation-jobs/{job_id}/cancel")
def cancel_literature_translation_job(
    job_id: str,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.cancel_translation_job(_owner_id(user), job_id)


@router.post("/lookup")
def lookup_literature_word(
    payload: LiteratureLookupRequest,
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.lookup(
        _owner_id(user),
        paper_id=payload.paper_id,
        selected_text=payload.selected_text,
        context=payload.context,
        target_language=payload.target_language,
    )


@router.post("/review")
def build_review_matrix(
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.review(_owner_id(user))


@router.get("/evidence")
def literature_evidence(
    user: AuthUser = Depends(get_current_user),
    service: LiteratureService = Depends(get_literature_service),
) -> dict:
    return service.evidence(_owner_id(user))
