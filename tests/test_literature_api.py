from __future__ import annotations

import base64
import hashlib
import io
import json
import shutil
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.api.routes_literature import get_literature_service, router
from app.api.routes_model_settings import router as model_settings_router
from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.core.exceptions import CampusAgentError
from app.literature.ai import LiteratureAI, chunk_translation_text
from app.literature.external import ExternalLiteratureClient
from app.literature.service import LiteratureService
from app.literature.store import LiteratureStore


class FakeTextChatClient:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def chat(
        self,
        owner_id: str,
        messages: list[dict],
        *,
        purpose: str,
        max_tokens: int = 1600,
        timeout_seconds: float = 120,
    ):
        self.calls.append(
            {
                "owner_id": owner_id,
                "messages": messages,
                "purpose": purpose,
                "max_tokens": max_tokens,
                "timeout_seconds": timeout_seconds,
            }
        )
        if purpose == "literature_full_text_translation":
            source = str(messages[-1]["content"]).split(
                "Source text:\n\n",
                1,
            )[-1]
            return SimpleNamespace(text=f"测试译文：\n\n{source}")
        if purpose == "literature_context_lookup":
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "term": "align",
                        "pronunciation": "/əˈlaɪn/",
                        "part_of_speech": "verb",
                        "contextual_translation": "对齐",
                        "context_reason": "用于描述多模态表示之间的关系。",
                        "candidates": [
                            {
                                "meaning": "排成直线",
                                "confidence": 0.18,
                                "reason": "字面义，但不符合当前语境。",
                                "part_of_speech": "verb",
                            },
                            {
                                "meaning": "使表示在语义空间中对齐",
                                "confidence": 0.92,
                                "reason": "与 multimodal representation 搭配。",
                                "part_of_speech": "verb",
                            },
                        ],
                    },
                    ensure_ascii=False,
                )
            )
        if purpose == "literature_related_papers":
            payload = json.loads(messages[-1]["content"])
            candidate_ids = [
                item["paper_id"] for item in payload.get("candidates", [])
            ]
            preferred = [
                paper_id
                for paper_id in ("paper-5", "paper-4", "paper-2")
                if paper_id in candidate_ids
            ][:2]
            return SimpleNamespace(
                text=json.dumps(
                    [
                        {
                            "paper_id": paper_id,
                            "relation": "共享 RAG 或证据推理主题。",
                            "confidence": 0.9 - index * 0.1,
                        }
                        for index, paper_id in enumerate(preferred)
                    ],
                    ensure_ascii=False,
                )
            )
        if purpose == "literature_paper_analysis_batch":
            payload = json.loads(messages[-1]["content"])
            evidence = payload["evidence"][0]
            quote = str(evidence["text"])[:120]
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "dimensions": {
                            "methods": {
                                "status": "reported",
                                "statement_type": "author_explicit",
                                "summary": "原文说明了研究方法。",
                                "evidence": [
                                    {
                                        "evidence_id": evidence["evidence_id"],
                                        "quote": quote,
                                    }
                                ],
                            },
                            "results": {
                                "status": "reported",
                                "statement_type": "experimental_result",
                                "summary": "原文报告了实验结果。",
                                "evidence": [
                                    {
                                        "evidence_id": evidence["evidence_id"],
                                        "quote": quote,
                                    }
                                ],
                            },
                            "baselines": {
                                "status": "reported",
                                "statement_type": "author_explicit",
                                "summary": "这个基线是模型补造的。",
                                "evidence": [
                                    {
                                        "evidence_id": "E9999",
                                        "quote": "不存在的基线数据",
                                    }
                                ],
                            },
                        }
                    },
                    ensure_ascii=False,
                )
            )
        if purpose == "literature_image_analysis":
            image_data = next(
                (
                    item.get("image_url", {}).get("url", "")
                    for item in messages[-1]["content"]
                    if isinstance(item, dict)
                    and item.get("type") == "image_url"
                ),
                "",
            )
            assert image_data.startswith("data:image/")
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "image_type": "architecture",
                        "main_content": "图中展示输入、编码器与输出之间的可见流程。",
                        "modules": ["Input", "Encoder", "Output"],
                        "connections": [
                            {
                                "from": "Input",
                                "to": "Encoder",
                                "relation": "feeds",
                                "direction": "left_to_right",
                            },
                            {
                                "from": "Encoder",
                                "to": "Output",
                                "relation": "produces",
                                "direction": "left_to_right",
                            },
                        ],
                        "axes": {"x": "", "y": "", "units": ""},
                        "legends": [],
                        "annotations": ["Input", "Encoder", "Output"],
                        "key_data": [],
                        "experiment_phenomenon": "",
                        "method_relation": "展示了编码器模块的数据流。",
                        "body_relation": "与正文所述模型结构一致。",
                        "unreadable": ["小字号标注可能需要人工核对。"],
                        "confidence": 0.86,
                    },
                    ensure_ascii=False,
                )
            )
        if purpose == "literature_review_outline":
            payload = json.loads(messages[-1]["content"])
            first_paper = payload["papers"][0]["paper_id"]
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "title": "检索增强教育证据综述",
                        "sections": [
                            {
                                "heading": "方法与证据",
                                "points": [
                                    {
                                        "text": "现有证据集中在检索对齐和可追溯归因。",
                                        "paper_ids": [first_paper],
                                    }
                                ],
                            }
                        ],
                        "gaps": ["缺少跨语料直接比较"],
                    },
                    ensure_ascii=False,
                )
            )
        return SimpleNamespace(text="这是 AI 生成的学术译文。\n\n第二段保留引用结构。")


@pytest.fixture
def literature_client():
    test_root = (
        Path(__file__).resolve().parents[1]
        / ".test-artifacts"
        / f"literature-{uuid.uuid4().hex}"
    )
    test_root.mkdir(parents=True)
    database_path = test_root / "literature.db"
    def external_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.openalex.org":
            work = {
                "id": "https://openalex.org/W123",
                "title": "External Retrieval Evidence Study",
                "publication_year": 2025,
                "publication_date": "2025-06-01",
                "authorships": [
                    {"author": {"display_name": "External Author"}}
                ],
                "primary_location": {
                    "source": {"display_name": "Open Research"},
                    "landing_page_url": "https://example.org/openalex-paper",
                },
                "cited_by_count": 12,
                "doi": "https://doi.org/10.1000/openalex",
                "keywords": [{"display_name": "RAG"}],
                "referenced_works": ["https://openalex.org/W456"],
                "is_retracted": False,
                "abstract_inverted_index": {
                    "Retrieval": [0],
                    "augmented": [1],
                    "generation": [2],
                    "supports": [3],
                    "evidence": [4],
                    "tracing.": [5],
                },
            }
            if request.url.path.startswith("/works/"):
                return httpx.Response(200, json=work)
            filter_value = request.url.params.get("filter", "")
            if "openalex_id:" in filter_value:
                referenced = {
                    **work,
                    "id": "https://openalex.org/W456",
                    "title": "Referenced Retrieval Baseline",
                    "doi": "https://doi.org/10.1000/referenced",
                }
                return httpx.Response(200, json={"results": [referenced]})
            if "cites:" in filter_value:
                citing = {
                    **work,
                    "id": "https://openalex.org/W789",
                    "title": "Citing Retrieval Follow-up",
                    "doi": "https://doi.org/10.1000/citing",
                }
                return httpx.Response(200, json={"results": [citing]})
            return httpx.Response(
                200,
                json={"results": [work]},
            )
        if request.url.host == "api.crossref.org":
            return httpx.Response(
                200,
                json={
                    "message": {
                        "items": [
                            {
                                "title": ["Crossref Literature Discovery"],
                                "DOI": "10.1000/crossref",
                                "URL": "https://doi.org/10.1000/crossref",
                                "author": [
                                    {"given": "Cross", "family": "Ref"}
                                ],
                                "issued": {"date-parts": [[2024, 1, 1]]},
                                "container-title": ["Research Journal"],
                                "is-referenced-by-count": 7,
                                "subject": ["Education", "Retrieval"],
                                "abstract": "<jats:p>Crossref metadata abstract.</jats:p>",
                            }
                        ]
                    }
                },
            )
        raise AssertionError(f"Unexpected external URL: {request.url}")

    fake_client = FakeTextChatClient()
    store = LiteratureStore(database_path)
    store.initialize_owner("student-a", seed=True)
    service = LiteratureService(
        store,
        ai=LiteratureAI(
            fake_client,
            vision_client=fake_client,
            model_name="fake-literature-model",
            vision_model_name="fake-vision-model",
        ),
        external=ExternalLiteratureClient(
            transport=httpx.MockTransport(external_handler)
        ),
    )
    identity = {
        "user": AuthUser(
            user_id="experience-anonymous",
            student_id="student-a",
        )
    }

    app = FastAPI()

    @app.exception_handler(CampusAgentError)
    async def handle_domain_error(_request: Request, exc: CampusAgentError):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "code": exc.code,
                "message": exc.message,
                "detail": exc.detail,
            },
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "code": "validation_error",
                "message": "请求参数校验失败",
                "detail": str(exc),
            },
        )

    app.include_router(router, prefix="/api/v1")
    app.include_router(model_settings_router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: identity["user"]
    app.dependency_overrides[get_literature_service] = lambda: service
    try:
        with TestClient(app) as client:
            yield client, identity, database_path
    finally:
        shutil.rmtree(test_root, ignore_errors=True)
        try:
            test_root.parent.rmdir()
        except OSError:
            pass


def test_search_filters_and_empty_result_are_explicit(literature_client) -> None:
    client, _, _ = literature_client

    multimodal = client.get(
        "/api/v1/literature/search",
        params={"q": "multimodal"},
    )
    vision = client.get(
        "/api/v1/literature/search",
        params={"tag": "Vision", "year": 2021},
    )
    empty = client.get(
        "/api/v1/literature/search",
        params={"q": "quantum-orchard"},
    )

    assert multimodal.status_code == 200
    assert multimodal.json()["status"] == "empty"
    assert multimodal.json()["items"] == []
    assert vision.json()["items"] == []
    assert empty.json()["status"] == "empty"
    assert "没有匹配文献" in empty.json()["message"]


def test_save_note_review_and_evidence_chain(literature_client) -> None:
    client, _, _ = literature_client

    saved = client.post(
        "/api/v1/literature/save",
        json={"paper_id": "paper-2"},
    )
    note = client.post(
        "/api/v1/literature/notes",
        json={
            "paper_id": "paper-2",
            "section": "evidence",
            "content": "多模态对齐可以作为教育问答的证据基础。",
        },
    )
    note_id = note.json()["note_id"]
    matrix = client.post("/api/v1/literature/review")
    evidence = client.get("/api/v1/literature/evidence")
    bootstrap = client.get("/api/v1/literature/bootstrap")

    assert saved.status_code == 200
    assert saved.json()["saved"] is True
    assert note.status_code == 200
    assert note.json()["source_url"].startswith("https://")
    assert matrix.status_code == 200
    row = next(
        item for item in matrix.json()["rows"] if item["paper_id"] == "paper-2"
    )
    assert row["source_url"] == "https://arxiv.org/"
    assert row["source_status"] == "needs_verification"
    assert row["note_count"] >= 1

    evidence_payload = evidence.json()
    assert evidence_payload["papers"] >= 2
    assert evidence_payload["notes"] >= 2
    assert evidence_payload["items"] == evidence_payload["evidence"]
    assert {item["kind"] for item in evidence_payload["items"]} == {
        "paper",
        "paper_note",
    }
    assert all(item["source"].startswith("https://") for item in evidence_payload["items"])
    assert any(
        item["note_id"] == note_id for item in bootstrap.json()["notes"]
    )


def test_state_persists_and_can_be_removed(literature_client) -> None:
    client, _, database_path = literature_client
    client.post("/api/v1/literature/save", json={"paper_id": "paper-3"})

    reloaded = LiteratureService(LiteratureStore(database_path))
    assert reloaded.saved("student-a")["count"] >= 2

    removed = client.delete("/api/v1/literature/saved/paper-3")
    assert removed.status_code == 200
    assert removed.json()["saved"] is False
    assert removed.json()["removed"] is True
    assert all(
        item["paper_id"] != "paper-3"
        for item in client.get("/api/v1/literature/saved").json()["items"]
    )


def test_literature_errors_use_stable_contract(literature_client) -> None:
    client, _, _ = literature_client

    missing_paper = client.post(
        "/api/v1/literature/save",
        json={"paper_id": "does-not-exist"},
    )
    blank_note = client.post(
        "/api/v1/literature/notes",
        json={
            "paper_id": "paper-1",
            "section": "method",
            "content": "   ",
        },
    )
    missing_note = client.delete("/api/v1/literature/notes/not-a-note")

    assert missing_paper.status_code == 404
    assert missing_paper.json()["code"] == "literature_paper_not_found"
    assert missing_paper.json()["message"]
    assert blank_note.status_code == 400
    assert blank_note.json()["code"] == "literature_invalid_input"
    assert missing_note.status_code == 404
    assert missing_note.json()["code"] == "literature_note_not_found"


def test_user_initiated_full_translation_is_chunked_and_cached(
    literature_client,
) -> None:
    client, _, _ = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    payload = {
        "paper_id": "paper-1",
        "source_text": (
            "Attention connects every pair of positions directly.\n\n"
            "This reduces sequential dependencies."
        ),
        "scope": "full_text",
        "target_language": "zh-CN",
    }

    first = client.post("/api/v1/literature/translate", json=payload)
    second = client.post("/api/v1/literature/translate", json=payload)
    forced = client.post(
        "/api/v1/literature/translate",
        json={**payload, "force": True},
    )

    assert first.status_code == 200
    assert first.json()["translated_text"]
    assert first.json()["from_cache"] is False
    assert first.json()["chunk_count"] >= 1
    assert first.json()["model"] == "fake-literature-model"
    assert second.json()["from_cache"] is True
    assert second.json()["translation_id"] == first.json()["translation_id"]
    assert forced.json()["from_cache"] is False
    translation_calls = [
        call
        for call in service.ai.client.calls
        if call["purpose"] == "literature_full_text_translation"
    ]
    assert len(translation_calls) == 2


def test_context_lookup_returns_ranked_meanings(literature_client) -> None:
    client, _, _ = literature_client
    response = client.post(
        "/api/v1/literature/lookup",
        json={
            "paper_id": "paper-2",
            "selected_text": "align",
            "context": (
                "The model uses transformers to align vision, language, and audio "
                "representations for downstream reasoning."
            ),
            "target_language": "zh-CN",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["contextual_translation"] == "对齐"
    assert [item["confidence"] for item in body["candidates"]] == [0.92, 0.18]
    assert body["candidates"][0]["meaning"].startswith("使表示")
    assert "align vision" in body["context_used"]


def test_full_text_chunks_preserve_paragraph_boundaries() -> None:
    source = "\n\n".join(
        f"Paragraph {index}. " + ("Evidence supports this claim. " * 220)
        for index in range(6)
    )
    chunks = chunk_translation_text(source)

    assert len(chunks) > 1
    assert all(len(chunk) <= 8_000 for chunk in chunks)
    assert chunks[0].startswith("Paragraph 0.")
    assert chunks[-1].startswith("Paragraph 5.")


def test_ai_features_report_unconfigured_without_fake_content(
    literature_client,
) -> None:
    client, _, _ = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    original_ai = service.ai
    service.ai = LiteratureAI(None)
    try:
        translation = client.post(
            "/api/v1/literature/translate",
            json={
                "paper_id": "paper-1",
                "source_text": "Attention connects positions directly.",
                "scope": "full_text",
                "target_language": "zh-CN",
            },
        )
        job = client.post(
            "/api/v1/literature/translation-jobs",
            json={
                "paper_id": "paper-1",
                "source_text": "Attention connects positions directly.",
                "scope": "full_text",
                "target_language": "zh-CN",
            },
        )
        lookup = client.post(
            "/api/v1/literature/lookup",
            json={
                "paper_id": "paper-1",
                "selected_text": "Attention",
                "context": "Attention connects positions directly.",
            },
        )
        related = client.get("/api/v1/literature/papers/paper-1/related")
    finally:
        service.ai = original_ai

    assert translation.status_code == 503
    assert translation.json()["code"] == "literature_ai_not_configured"
    assert job.status_code == 503
    assert job.json()["code"] == "literature_ai_not_configured"
    assert lookup.status_code == 503
    assert lookup.json()["code"] == "literature_ai_not_configured"
    assert related.status_code == 200
    assert related.json()["ai_status"] == "not_configured"
    assert all(item["source_url"] for item in related.json()["items"])


def test_highlights_reading_progress_and_citation_export(
    literature_client,
) -> None:
    client, _, _ = literature_client
    quote = "transformer architecture based entirely on attention"
    created = client.post(
        "/api/v1/literature/papers/paper-1/highlights",
        json={
            "quote": quote,
            "color": "green",
            "note": "这是论文的核心架构主张。",
        },
    )
    progress = client.put(
        "/api/v1/literature/papers/paper-1/progress",
        json={
            "position_percent": 46.5,
            "anchor_text": "Method",
        },
    )
    reading = client.get("/api/v1/literature/papers/paper-1")
    bibtex = client.get(
        "/api/v1/literature/papers/paper-1/citation",
        params={"format": "bibtex"},
    )
    ris = client.get(
        "/api/v1/literature/papers/paper-1/citation",
        params={"format": "ris"},
    )

    assert created.status_code == 200
    highlight = created.json()
    assert highlight["start_offset"] is not None
    assert highlight["end_offset"] > highlight["start_offset"]
    assert progress.status_code == 200
    assert progress.json()["position_percent"] == 46.5
    assert reading.json()["highlights"][0]["note"].startswith("这是论文")
    assert reading.json()["reading_progress"]["position_percent"] == 46.5
    assert bibtex.status_code == 200
    assert bibtex.json()["filename"].endswith(".bib")
    assert "@article{" in bibtex.json()["content"]
    assert "Attention Is All You Need" in bibtex.json()["content"]
    assert ris.json()["filename"].endswith(".ris")
    assert "TY  - JOUR" in ris.json()["content"]

    updated = client.patch(
        f"/api/v1/literature/highlights/{highlight['highlight_id']}",
        json={"color": "blue", "note": "已经人工核对。"},
    )
    assert updated.status_code == 200
    assert updated.json()["color"] == "blue"
    deleted = client.delete(
        f"/api/v1/literature/highlights/{highlight['highlight_id']}"
    )
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True


def test_owner_isolation_prefers_student_id(literature_client) -> None:
    client, identity, _ = literature_client
    client.post("/api/v1/literature/save", json={"paper_id": "paper-3"})

    identity["user"] = AuthUser(
        user_id="experience-anonymous",
        student_id="student-b",
    )
    other_saved = client.get("/api/v1/literature/saved").json()["items"]

    assert all(item["paper_id"] != "paper-3" for item in other_saved)
    client.post("/api/v1/literature/save", json={"paper_id": "paper-3"})

    identity["user"] = AuthUser(
        user_id="experience-anonymous",
        student_id="student-a",
    )
    original_saved = client.get("/api/v1/literature/saved").json()["items"]
    assert any(item["paper_id"] == "paper-3" for item in original_saved)


def test_legacy_import_is_one_time_and_does_not_overwrite(literature_client) -> None:
    client, _, _ = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    first = service.import_legacy_state(
        "legacy-owner",
        saved_papers={"paper-2"},
        notes=[
            {
                "note_id": "legacy-note-1",
                "paper_id": "paper-2",
                "section": "method",
                "content": "已从旧匿名体验状态迁移。",
                "created_at": "2026-11-20",
            }
        ],
    )
    second = service.import_legacy_state(
        "legacy-owner",
        saved_papers={"paper-3"},
        notes=[],
    )

    saved = service.saved("legacy-owner")
    notes = service.notes("legacy-owner")
    assert first["imported"] is True
    assert second["imported"] is False
    assert [item["paper_id"] for item in saved["items"]] == ["paper-2"]
    assert notes["count"] == 1
    assert notes["items"][0]["source_url"].startswith("https://")


def test_local_paper_import_reading_structure_and_related_literature(
    literature_client,
) -> None:
    client, identity, _ = literature_client
    source = (
        "Local Retrieval Paper\n\n"
        "Abstract\n"
        "This study evaluates retrieval-augmented generation for educational "
        "evidence tracing.\n\n"
        "Method\n"
        "We combine dense retrieval with attributed generation and compare "
        "citation coverage across two corpora.\n\n"
        "Results\n"
        "The method improves traceability while retrieval quality remains the "
        "main sensitivity.\n\n"
        "Limitations\n"
        "The evaluation uses a small corpus and does not test multilingual recall."
    )
    payload = {
        "filename": "local-retrieval.md",
        "content_base64": base64.b64encode(source.encode("utf-8")).decode(),
        "title": "Local Retrieval Evidence Study",
        "authors": ["ZXY"],
        "year": 2026,
        "venue": "Local Research",
        "tags": ["RAG", "Education", "Evidence"],
        "domain": "教育人工智能 · 检索增强",
        "extension": "延伸到课程资料问答和可追溯证据链。",
        "source_url": "https://example.org/local-retrieval",
    }

    imported = client.post("/api/v1/literature/papers/import", json=payload)
    duplicate = client.post("/api/v1/literature/papers/import", json=payload)

    assert imported.status_code == 200
    body = imported.json()
    paper_id = body["paper"]["paper_id"]
    assert body["status"] == "created"
    assert body["paper"]["is_local"] is True
    assert body["paper"]["saved"] is True
    assert "retrieval-augmented generation" in body["paper"]["abstract"]
    assert "dense retrieval" in body["paper"]["method"]
    assert "small corpus" in body["paper"]["limitation"]
    assert duplicate.json()["status"] == "duplicate"
    assert duplicate.json()["paper"]["paper_id"] == paper_id

    reading = client.get(f"/api/v1/literature/papers/{paper_id}")
    related = client.get(f"/api/v1/literature/papers/{paper_id}/related")
    note = client.post(
        "/api/v1/literature/notes",
        json={
            "paper_id": paper_id,
            "section": "limitation",
            "content": "本地论文的局限章节明确说明语料较小。",
        },
    )
    translation = client.post(
        "/api/v1/literature/translate",
        json={
            "paper_id": paper_id,
            "source_text": reading.json()["full_text"],
            "scope": "full_text",
            "target_language": "zh-CN",
        },
    )
    evidence = client.get("/api/v1/literature/evidence")
    full_text_search = client.get(
        "/api/v1/literature/search",
        params={"q": "multilingual recall"},
    )

    assert reading.status_code == 200
    assert "Limitations" in reading.json()["full_text"]
    assert reading.json()["domain"] == "教育人工智能 · 检索增强"
    assert reading.json()["extension"]
    assert related.status_code == 200
    assert related.json()["ai_status"] == "not_configured"
    assert related.json()["paper_limitation"].startswith("The evaluation")
    assert related.json()["items"] == []
    allowed_ids = {
        item["paper_id"]
        for item in client.get("/api/v1/literature/search").json()["items"]
    }
    assert all(
        item["paper_id"] in allowed_ids for item in related.json()["items"]
    )
    assert note.status_code == 200
    assert note.json()["source_url"] == "https://example.org/local-retrieval"
    assert translation.status_code == 200
    assert translation.json()["translated_text"]
    assert any(
        item["paper_id"] == paper_id and item.get("match_excerpt")
        for item in full_text_search.json()["items"]
    )
    assert any(
        item["kind"] == "paper" and item["id"] == paper_id
        for item in evidence.json()["items"]
    )
    identity["user"] = AuthUser(
        user_id="experience-anonymous",
        student_id="student-b",
    )
    assert client.get(f"/api/v1/literature/papers/{paper_id}").status_code == 404


def test_local_pdf_and_docx_import_extract_readable_text(literature_client) -> None:
    from docx import Document
    from reportlab.pdfgen import canvas

    client, _, _ = literature_client
    pdf_buffer = io.BytesIO()
    pdf = canvas.Canvas(pdf_buffer)
    pdf.drawString(72, 760, "PDF Local Paper")
    pdf.drawString(
        72,
        730,
        "Abstract This PDF evaluates retrieval evidence for educational answers.",
    )
    pdf.drawString(
        72,
        700,
        "Method We compare dense retrieval and attributed generation.",
    )
    pdf.save()

    docx_buffer = io.BytesIO()
    document = Document()
    document.add_heading("DOCX Local Paper", level=1)
    document.add_paragraph(
        "Abstract This document tests local paper extraction and reading."
    )
    document.add_heading("Limitations", level=2)
    document.add_paragraph("The sample size is limited.")
    document.save(docx_buffer)

    for filename, content in (
        ("local-paper.pdf", pdf_buffer.getvalue()),
        ("local-paper.docx", docx_buffer.getvalue()),
    ):
        response = client.post(
            "/api/v1/literature/papers/import",
            json={
                "filename": filename,
                "content_base64": base64.b64encode(content).decode(),
                "tags": ["Education"],
            },
        )
        assert response.status_code == 200
        paper_id = response.json()["paper"]["paper_id"]
        reading = client.get(f"/api/v1/literature/papers/{paper_id}").json()
        assert reading["full_text"]
        assert reading["file_type"] in {"pdf", "docx"}
        if reading["file_type"] == "pdf":
            parsed = client.get(
                f"/api/v1/literature/papers/{paper_id}/document"
            ).json()
            page = parsed["layout"]["pages"][0]
            assert page["page_width"] > page["page_height"] * 0
            assert page["quality"]["block_count"] >= 1
            assert page["blocks"][0]["type"] in {
                "heading",
                "paragraph",
                "equation",
                "list",
                "reference",
                "unknown",
            }


def test_official_external_search_and_save_to_library(literature_client) -> None:
    client, _, _ = literature_client
    openalex = client.get(
        "/api/v1/literature/search/external",
        params={"provider": "openalex", "q": "retrieval evidence"},
    )
    crossref = client.get(
        "/api/v1/literature/search/external",
        params={"provider": "crossref", "q": "literature discovery"},
    )

    assert openalex.status_code == 200
    assert crossref.status_code == 200
    openalex_item = openalex.json()["items"][0]
    crossref_item = crossref.json()["items"][0]
    assert openalex_item["provider"] == "openalex"
    assert openalex_item["external"] is True
    assert openalex_item["source_status"] == "external_index"
    assert "Retrieval augmented generation supports evidence tracing." == (
        openalex_item["abstract"]
    )
    assert crossref_item["provider"] == "crossref"
    assert crossref_item["abstract"] == "Crossref metadata abstract."
    assert all(
        item["source_url"].startswith("https://")
        for item in [*openalex.json()["items"], *crossref.json()["items"]]
    )

    saved = client.post(
        "/api/v1/literature/external/save",
        json=openalex_item,
    )
    assert saved.status_code == 200
    stored = saved.json()["paper"]
    assert stored["is_external"] is True
    assert stored["saved"] is True
    assert stored["full_text"] == ""
    reading = client.get(f"/api/v1/literature/papers/{stored['paper_id']}")
    assert reading.status_code == 200
    assert reading.json()["has_full_text"] is False
    assert reading.json()["abstract"].startswith("Retrieval augmented")

    local = client.get(
        "/api/v1/literature/search",
        params={"q": "evidence tracing"},
    ).json()
    assert any(item["paper_id"] == stored["paper_id"] for item in local["items"])

    repeated = client.get(
        "/api/v1/literature/search/external",
        params={"provider": "openalex", "q": "retrieval evidence"},
    ).json()
    assert repeated["items"][0]["saved"] is True
    assert repeated["items"][0]["stored_paper_id"] == stored["paper_id"]


def test_external_source_failure_is_explicit_and_local_search_still_works(
    literature_client,
) -> None:
    client, _, _ = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    original_external = service.external

    def fail_request(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network unavailable", request=request)

    service.external = ExternalLiteratureClient(
        transport=httpx.MockTransport(fail_request)
    )
    try:
        external = client.get(
            "/api/v1/literature/search/external",
            params={"provider": "openalex", "q": "retrieval"},
        )
        local = client.get(
            "/api/v1/literature/search",
            params={"q": "transformer"},
        )
    finally:
        service.external = original_external

    assert external.status_code == 503
    assert external.json()["code"] == "external_literature_unavailable"
    assert local.status_code == 200
    assert local.json()["items"] == []


def test_citation_graph_and_identifier_verification(literature_client) -> None:
    client, _, _ = literature_client
    external = client.get(
        "/api/v1/literature/search/external",
        params={"provider": "openalex", "q": "retrieval evidence"},
    ).json()["items"][0]
    saved = client.post(
        "/api/v1/literature/external/save",
        json=external,
    ).json()["paper"]
    paper_id = saved["paper_id"]

    references = client.get(
        f"/api/v1/literature/papers/{paper_id}/citation-graph",
        params={"direction": "references"},
    )
    citations = client.get(
        f"/api/v1/literature/papers/{paper_id}/citation-graph",
        params={"direction": "citations"},
    )
    verification = client.get(
        f"/api/v1/literature/papers/{paper_id}/verification"
    )

    assert references.status_code == 200
    assert references.json()["items"][0]["title"] == "Referenced Retrieval Baseline"
    assert citations.status_code == 200
    assert citations.json()["items"][0]["title"] == "Citing Retrieval Follow-up"
    assert verification.status_code == 200
    assert verification.json()["status"] == "verified"
    assert verification.json()["retracted"] is False


def test_screening_collections_and_csl_json(literature_client) -> None:
    client, _, _ = literature_client
    screening = client.put(
        "/api/v1/literature/papers/paper-1/screening",
        json={"status": "included", "reason": "符合综述主题"},
    )
    summary = client.get("/api/v1/literature/screening")
    collection = client.post(
        "/api/v1/literature/collections",
        json={"name": "开题综述", "description": "教育多模态证据"},
    )
    collection_id = collection.json()["collection_id"]
    added = client.post(
        f"/api/v1/literature/collections/{collection_id}/items",
        json={"paper_id": "paper-1"},
    )
    collections = client.get("/api/v1/literature/collections")
    export = client.get("/api/v1/literature/export/csl-json")
    imported = client.post(
        "/api/v1/literature/import/csl-json",
        json={
            "items": [
                {
                    "id": "zotero-item-1",
                    "title": "CSL Imported Evidence Paper",
                    "author": [{"given": "CSL", "family": "Author"}],
                    "issued": {"date-parts": [[2026]]},
                    "container-title": "Zotero Journal",
                    "DOI": "10.1000/csl",
                    "URL": "https://doi.org/10.1000/csl",
                    "abstract": "Imported from Zotero.",
                    "keyword": "Education; Evidence",
                }
            ]
        },
    )

    assert screening.status_code == 200
    assert summary.json()["counts"]["included"] == 1
    assert summary.json()["items"][0]["reason"] == "符合综述主题"
    assert added.json()["added"] is True
    assert collections.json()["items"][0]["paper_ids"] == ["paper-1"]
    assert export.status_code == 200
    assert export.json()[0]["title"]
    assert imported.status_code == 200
    assert imported.json()["created"] == 1
    assert imported.json()["paper_ids"]

    removed = client.delete(
        f"/api/v1/literature/collections/{collection_id}/items/paper-1"
    )
    deleted = client.delete(
        f"/api/v1/literature/collections/{collection_id}"
    )
    assert removed.json()["removed"] is True
    assert deleted.json()["deleted"] is True


def test_review_outline_uses_only_provided_papers(literature_client) -> None:
    client, _, _ = literature_client
    response = client.post("/api/v1/literature/review/outline")

    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "检索增强教育证据综述"
    assert body["sections"][0]["heading"] == "方法与证据"
    cited_id = body["sections"][0]["points"][0]["paper_ids"][0]
    assert cited_id in body["papers"]


def test_local_paper_rejects_unsupported_file_type(literature_client) -> None:
    client, _, _ = literature_client
    response = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "paper.exe",
            "content_base64": base64.b64encode(b"not a paper").decode(),
        },
    )

    assert response.status_code == 400
    assert response.json()["code"] == "literature_invalid_input"
    assert "不支持的论文格式" in response.json()["message"]


def test_literature_feature_exposes_independent_lifecycle_files() -> None:
    root = Path(__file__).resolve().parents[1]
    script = (root / "static" / "features" / "literature" / "index.js").read_text(
        encoding="utf-8"
    )
    stylesheet = (
        root / "static" / "styles" / "features" / "literature.css"
    ).read_text(encoding="utf-8")

    assert "registerView('literature'" in script
    assert "function mount(" in script
    assert "function unmount(" in script
    assert "`${API_ROOT}/bootstrap`" in script
    assert "literature.paper.saved" in script
    assert "literature.note.created" in script
    assert "`${API_ROOT}/translate`" in script
    assert "`${API_ROOT}/lookup`" in script
    assert "data-translate-full" in script
    assert "data-literature-translatable" in script
    assert "data-local-paper-import" in script
    assert "data-open-reading" in script
    assert "data-translate-reading" in script
    assert "data-save-highlight" in script
    assert "data-save-progress" in script
    assert "data-export-citation" in script
    assert "renderAnnotatedText" in script
    assert "data-save-screening" in script
    assert "data-collection-form" in script
    assert "data-csl-import-form" in script
    assert "data-generate-outline" in script
    assert "data-verify-paper" in script
    assert "data-citation-graph-direction" in script
    assert "data-quick-import" in script
    assert "data-toggle-immersive" in script
    assert "handleKeydown" in script
    assert "literature-reading-progress" in script
    assert "`${API_ROOT}/papers/import`" in script
    assert "/related?limit=5" in script
    assert "`${API_ROOT}/search/external?" in script
    assert "`${API_ROOT}/external/save`" in script
    assert "data-save-external" in script
    assert "已自动改用本地全文检索" in script
    assert "/api/v1/demo/literature" not in script
    assert ".literature-feature" in stylesheet
    assert ".literature-lookup" in stylesheet
    assert ".literature-reading-layout" in stylesheet
    assert ".literature-import-form" in stylesheet
    assert ".literature-reader-modes" in stylesheet
    assert ".literature-image-modal" in stylesheet
    assert ".literature-original-reader" in stylesheet


class _BlockingTranslationClient:
    def __init__(self) -> None:
        self.release = threading.Event()
        self.calls = 0
        self.lock = threading.Lock()

    def chat(
        self,
        owner_id: str,
        messages: list[dict],
        *,
        purpose: str,
        max_tokens: int = 1600,
        timeout_seconds: float = 120,
    ):
        del owner_id, messages, max_tokens, timeout_seconds
        assert purpose == "literature_full_text_translation"
        with self.lock:
            self.calls += 1
        assert self.release.wait(5)
        return SimpleNamespace(
            text="\n\n".join(
                f"后台译文第 {index} 段保留原始结构。"
                for index in range(1, 21)
            )
        )


class _TimeoutThenSuccessClient(_BlockingTranslationClient):
    def __init__(self) -> None:
        super().__init__()
        self.failures_remaining = 2

    def chat(self, *args, **kwargs):
        if self.failures_remaining > 0:
            self.failures_remaining -= 1
            raise TimeoutError("simulated model timeout")
        return SimpleNamespace(text="重试后的完整译文保留引用 [1]。")


class _StructuredLongTranslationClient:
    def __init__(self) -> None:
        self.calls = 0

    def chat(
        self,
        owner_id: str,
        messages: list[dict],
        *,
        purpose: str,
        max_tokens: int = 1600,
        timeout_seconds: float = 120,
    ):
        del owner_id, max_tokens, timeout_seconds
        assert purpose == "literature_full_text_translation"
        self.calls += 1
        content = str(messages[-1]["content"])
        source = content.split("Source text:\n\n", 1)[-1]
        translated_lines = []
        for index, line in enumerate(source.splitlines()):
            if not line.strip():
                translated_lines.append("")
                continue
            paragraph_match = __import__("re").search(
                r"Paragraph\s+(\d+)",
                line,
            )
            paragraph_index = (
                paragraph_match.group(1) if paragraph_match else str(index)
            )
            marker = " ".join(
                __import__("re").findall(r"\[\d+\]", line)
            )
            protected_terms = " ".join(
                __import__("re").findall(
                    r"\b[A-Z]{2,}(?:-[A-Z0-9]+)*\b",
                    source,
                )
            )
            translated_lines.append(
                f"第{paragraph_index}段译文 {marker} {protected_terms} "
                + "".join(
                    f"保留段落结构{part}。"
                    for part in range(max(1, len(line) // 50))
                )
            )
        return SimpleNamespace(text="\n".join(translated_lines))


class _SecondChunkFailureClient:
    def __init__(self) -> None:
        self.calls = 0

    def chat(
        self,
        owner_id: str,
        messages: list[dict],
        *,
        purpose: str,
        max_tokens: int = 1600,
        timeout_seconds: float = 120,
    ):
        del owner_id, max_tokens, timeout_seconds
        assert purpose == "literature_full_text_translation"
        self.calls += 1
        source = str(messages[-1]["content"]).split("Source text:\n\n", 1)[-1]
        if "FAIL-CHUNK" in source:
            raise TimeoutError("second chunk timed out")
        return SimpleNamespace(
            text="第一段完整译文 [1] " + "".join(
                f"方法步骤{index}。" for index in range(500)
            )
        )


class _FailingVisionClient:
    def chat(
        self,
        owner_id: str,
        messages: list[dict],
        *,
        purpose: str,
        max_tokens: int = 1600,
        timeout_seconds: float = 120,
    ):
        del owner_id, messages, max_tokens, timeout_seconds
        if purpose == "literature_image_analysis":
            raise TimeoutError("simulated vision timeout")
        raise AssertionError(f"Unexpected purpose: {purpose}")


def _wait_for_job(service: LiteratureService, owner_id: str, job_id: str):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        job = service.translation_job(owner_id, job_id)
        if job["status"] in {"completed", "failed"}:
            return job
        time.sleep(0.03)
    raise AssertionError("translation job did not reach a terminal state")


def _wait_for_image_analysis(
    client: TestClient,
    paper_id: str,
    *,
    timeout: float = 10,
):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = client.get(
            f"/api/v1/literature/papers/{paper_id}/images"
        ).json()
        active = (
            status.get("status_counts", {}).get("pending", 0)
            + status.get("status_counts", {}).get("running", 0)
        )
        if active == 0:
            return status
        time.sleep(0.05)
    raise AssertionError("image analysis did not reach a terminal state")


def test_translation_jobs_deduplicate_and_survive_worker_restart(
    literature_client,
) -> None:
    client, _, database_path = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    blocking = _BlockingTranslationClient()
    service.ai.client = blocking
    payload = {
        "paper_id": "paper-1",
        "source_text": "Evidence remains traceable.\n\n" * 20,
        "scope": "full_text",
        "target_language": "zh-CN",
    }
    started = [
        client.post("/api/v1/literature/translation-jobs", json=payload)
        for _ in range(5)
    ]
    first = started[0]
    assert all(response.status_code == 202 for response in started)
    assert len({response.json()["job_id"] for response in started}) == 1
    assert all(response.json()["deduplicated"] for response in started[1:])
    call_deadline = time.monotonic() + 3
    while blocking.calls < 1 and time.monotonic() < call_deadline:
        time.sleep(0.01)
    with ThreadPoolExecutor(max_workers=5) as executor:
        polls = list(
            executor.map(
                lambda _index: client.get(
                    f"/api/v1/literature/translation-jobs/{first.json()['job_id']}"
                ),
                range(5),
            )
        )
    assert all(response.status_code == 200 for response in polls)
    assert blocking.calls == 1
    other_paper = client.get("/api/v1/literature/papers/paper-2")
    assert other_paper.status_code == 200
    resumed = client.get(
        "/api/v1/literature/translation-jobs/resume",
        params={
            "paper_id": "paper-1",
            "job_id": first.json()["job_id"],
            "request_key": first.json()["request_key"],
        },
    )
    assert resumed.status_code == 200
    assert resumed.json()["job_id"] == first.json()["job_id"]
    recovered_by_key = client.get(
        "/api/v1/literature/translation-jobs/resume",
        params={
            "paper_id": "paper-1",
            "job_id": "stale-local-storage-job",
            "request_key": first.json()["request_key"],
        },
    )
    assert recovered_by_key.json()["job_id"] == first.json()["job_id"]
    blocking.release.set()
    completed = _wait_for_job(
        service,
        "student-a",
        first.json()["job_id"],
    )
    assert completed["status"] == "completed", completed.get("error_message")
    assert completed["translated_text"]
    assert blocking.calls == 1

    restart_path = database_path.parent / "restart.db"
    store = LiteratureStore(restart_path)
    store.initialize_owner("student-a", seed=True)
    source = "Queued translation survives service restart."
    source_hash = __import__("hashlib").sha256(source.encode()).hexdigest()
    queued, _ = store.create_translation_job(
        "student-a",
        paper_id="paper-1",
        scope="full_text",
        target_language="zh-CN",
        source_sha256=source_hash,
        source_text=source,
        request_key="restart-test",
    )
    assert store.claim_translation_job(
        "student-a",
        queued["job_id"],
        worker_id="interrupted-worker",
    )
    restored = LiteratureService(
        store,
        ai=LiteratureAI(FakeTextChatClient(), model_name="restart-model"),
    )
    try:
        recovered = _wait_for_job(
            restored,
            "student-a",
            queued["job_id"],
        )
        assert recovered["status"] == "completed"
        assert recovered["translation_id"]
    finally:
        restored.shutdown_translations()


def test_translation_model_timeout_is_retryable_and_not_completed(
    literature_client,
) -> None:
    client, _, _ = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    timeout_client = _TimeoutThenSuccessClient()
    service.ai.client = timeout_client
    payload = {
        "paper_id": "paper-1",
        "source_text": "This source keeps citation [1] for retry testing.",
        "force": True,
    }
    started = client.post("/api/v1/literature/translation-jobs", json=payload)
    failed = _wait_for_job(
        service,
        "student-a",
        started.json()["job_id"],
    )
    assert failed["status"] == "failed"
    assert failed["error_code"] == "literature_translation_chunk_failed"
    assert "literature_ai_timeout" in failed["error_message"]
    assert failed["retryable"] is True

    retried = client.post(
        f"/api/v1/literature/translation-jobs/{failed['job_id']}/retry"
    )
    assert retried.status_code == 202
    completed = _wait_for_job(service, "student-a", failed["job_id"])
    assert completed["status"] == "completed"
    assert completed["translated_text"].startswith("重试后的完整译文")


def test_failed_chunk_preserves_previous_chunk_and_reports_location(
    literature_client,
) -> None:
    client, _, _ = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    failing_client = _SecondChunkFailureClient()
    service.ai.client = failing_client
    first = "Good section [1]. " + ("Evidence sentence. " * 380)
    second = "FAIL-CHUNK [2]. " + ("Failing section. " * 360)
    started = client.post(
        "/api/v1/literature/translation-jobs",
        json={
            "paper_id": "paper-1",
            "source_text": f"{first}\n\n{second}",
            "force": True,
        },
    )
    failed = _wait_for_job(service, "student-a", started.json()["job_id"])
    assert failed["status"] == "failed"
    assert failed["completed_chunks"] == 1
    assert failed["total_chunks"] >= 2
    assert "第 2/" in failed["error_message"]
    assert failed["error_code"] == "literature_translation_chunk_failed"
    assert failing_client.calls >= 3
    resumed_client = _StructuredLongTranslationClient()
    service.ai.client = resumed_client
    retried = client.post(
        f"/api/v1/literature/translation-jobs/{failed['job_id']}/retry"
    )
    assert retried.status_code == 202
    completed = _wait_for_job(service, "student-a", failed["job_id"])
    assert completed["status"] == "completed", completed.get("error_message")
    assert resumed_client.calls == 1


def test_translation_capacity_is_bounded_per_user(
    literature_client,
) -> None:
    client, _, _ = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    blocking = _BlockingTranslationClient()
    service.ai.client = blocking
    first = client.post(
        "/api/v1/literature/translation-jobs",
        json={"paper_id": "paper-1", "source_text": "First queued task."},
    )
    second = client.post(
        "/api/v1/literature/translation-jobs",
        json={"paper_id": "paper-1", "source_text": "Second queued task."},
    )
    third = client.post(
        "/api/v1/literature/translation-jobs",
        json={"paper_id": "paper-1", "source_text": "Third queued task."},
    )
    assert first.status_code == 202
    assert second.status_code == 202
    assert third.status_code == 429
    assert third.json()["code"] == "literature_translation_capacity_exceeded"
    blocking.release.set()
    _wait_for_job(service, "student-a", first.json()["job_id"])
    _wait_for_job(service, "student-a", second.json()["job_id"])


def test_translation_state_machine_rejects_terminal_regressions(
    literature_client,
) -> None:
    from app.literature.errors import LiteratureTranslationJobConflictError

    client, _, database_path = literature_client
    store = LiteratureStore(database_path)
    store.initialize_owner("student-a", seed=True)
    job, _ = store.create_translation_job(
        "student-a",
        paper_id="paper-1",
        scope="full_text",
        target_language="zh-CN",
        source_sha256="a" * 64,
        source_text="State machine test source.",
        request_key="state-machine",
    )
    claimed = store.claim_translation_job(
        "student-a",
        job["job_id"],
        worker_id="state-test-worker",
    )
    assert claimed["status"] == "running"
    completed = store.complete_translation_job(
        "student-a",
        job["job_id"],
        worker_id="state-test-worker",
        translated_text="状态机测试译文。",
        chunk_count=1,
        provider="test",
        model_name="test-model",
    )
    assert completed["status"] == "completed"
    with pytest.raises(LiteratureTranslationJobConflictError):
        store.update_translation_job(
            "student-a",
            job["job_id"],
            status="running",
        )
    with pytest.raises(LiteratureTranslationJobConflictError):
        store.update_translation_job(
            "student-a",
            job["job_id"],
            status="failed",
        )
    failed_job, _ = store.create_translation_job(
        "student-a",
        paper_id="paper-1",
        scope="full_text",
        target_language="zh-CN",
        source_sha256="b" * 64,
        source_text="Failed state test source.",
        request_key="state-machine-failed",
    )
    store.claim_translation_job(
        "student-a",
        failed_job["job_id"],
        worker_id="state-test-worker-2",
    )
    store.update_translation_job(
        "student-a",
        failed_job["job_id"],
        status="failed",
        error_code="test_failure",
    )
    with pytest.raises(LiteratureTranslationJobConflictError):
        store.update_translation_job(
            "student-a",
            failed_job["job_id"],
            status="completed",
        )
    assert store.retry_translation_job(
        "student-a",
        failed_job["job_id"],
    )["status"] == "queued"
    assert store.claim_translation_job(
        "student-a",
        failed_job["job_id"],
        worker_id="replacement-worker",
    )["status"] == "running"
    from app.literature.errors import LiteratureStoreError

    with pytest.raises(LiteratureStoreError):
        store.save_translation_job_chunk(
            "student-a",
            failed_job["job_id"],
            chunk_index=0,
            chunk_count=1,
            translated_text="旧执行器不得写入。",
            fingerprint="stale",
            chunk_sha256="stale",
            worker_id="state-test-worker-2",
        )
    import sqlite3

    with sqlite3.connect(database_path) as db:
        statuses = {
            row[0]
            for row in db.execute(
                "SELECT status FROM literature_translation_jobs"
            ).fetchall()
        }
        db.execute(
            "UPDATE literature_translation_jobs SET updated_at = ? "
            "WHERE job_id = ?",
            ("2000-01-01T00:00:00+00:00", job["job_id"]),
        )
        db.commit()
    assert statuses <= {"queued", "running", "completed", "failed", "cancelled"}
    store.prune_all_translation_jobs(retention_days=1)
    assert store.get_translation_job(
        "student-a",
        job_id=job["job_id"],
    ) is None


def test_concurrent_translation_job_creation_is_atomic(
    literature_client,
) -> None:
    client, _, database_path = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    store = service.store
    payload = {
        "owner_id": "student-a",
        "paper_id": "paper-1",
        "scope": "full_text",
        "target_language": "zh-CN",
        "source_sha256": "c" * 64,
        "source_text": "Concurrent creation source.",
        "request_key": "concurrent-create",
    }
    with ThreadPoolExecutor(max_workers=5) as executor:
        results = list(
            executor.map(
                lambda _index: store.create_translation_job(**payload),
                range(5),
            )
        )
    assert len({result[0]["job_id"] for result in results}) == 1
    assert sum(1 for _job, duplicate in results if not duplicate) == 1


def test_simultaneous_translation_clicks_reuse_one_durable_job(
    literature_client,
) -> None:
    client, _, _ = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    payload = {
        "paper_id": "paper-1",
        "source_text": (
            "Introduction [1]\n\n"
            "The proposed model preserves citations [2] and equation $E=mc^2$."
        ),
        "scope": "full_text",
        "target_language": "zh-CN",
        "force": False,
    }

    def start_translation(_index: int):
        response = client.post(
            "/api/v1/literature/translation-jobs",
            json=payload,
        )
        assert response.status_code == 202, response.json()
        return response.json()

    with ThreadPoolExecutor(max_workers=5) as executor:
        responses = list(executor.map(start_translation, range(5)))

    job_ids = {
        response["job_id"]
        for response in responses
        if response.get("job_id")
    }
    assert len(job_ids) == 1
    with service.store._connect() as database:
        count = database.execute(
            "SELECT COUNT(*) AS count FROM literature_translation_jobs "
            "WHERE owner_id = ? AND paper_id = ?",
            ("student-a", "paper-1"),
        ).fetchone()["count"]
    assert count == 1


def test_translation_jobs_are_owner_isolated(literature_client) -> None:
    client, identity, _ = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    blocking = _BlockingTranslationClient()
    service.ai.client = blocking
    started = client.post(
        "/api/v1/literature/translation-jobs",
        json={"paper_id": "paper-1", "source_text": "Owner isolation source."},
    )
    job_id = started.json()["job_id"]
    identity["user"] = AuthUser(
        user_id="experience-anonymous",
        student_id="student-b",
    )
    assert client.get(
        f"/api/v1/literature/translation-jobs/{job_id}"
    ).status_code == 404
    resumed = client.get(
        "/api/v1/literature/translation-jobs/resume",
        params={"paper_id": "paper-1", "job_id": job_id},
    )
    assert resumed.status_code == 200
    assert resumed.json()["job_id"] != job_id
    blocking.release.set()
    _wait_for_job(service, "student-a", job_id)


def test_cancelled_task_cannot_be_overwritten_by_worker_completion(
    literature_client,
) -> None:
    client, _, _ = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    blocking = _BlockingTranslationClient()
    service.ai.client = blocking
    started = client.post(
        "/api/v1/literature/translation-jobs",
        json={"paper_id": "paper-1", "source_text": "Cancellation source."},
    )
    job_id = started.json()["job_id"]
    deadline = time.monotonic() + 3
    while blocking.calls < 1 and time.monotonic() < deadline:
        time.sleep(0.01)
    cancelled = client.post(
        f"/api/v1/literature/translation-jobs/{job_id}/cancel"
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    blocking.release.set()
    time.sleep(0.3)
    final = client.get(
        f"/api/v1/literature/translation-jobs/{job_id}"
    ).json()
    assert final["status"] == "cancelled"
    retry = client.post(
        f"/api/v1/literature/translation-jobs/{job_id}/retry"
    )
    assert retry.status_code == 409


def test_async_translation_cache_force_and_long_chunk_order(
    literature_client,
) -> None:
    client, _, _ = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    long_client = _StructuredLongTranslationClient()
    service.ai.client = long_client
    source = "\n\n".join(
        f"Paragraph {index}. Evidence [1] " + ("Detailed method text. " * 90)
        for index in range(18)
    )
    payload = {
        "paper_id": "paper-1",
        "source_text": source,
        "scope": "full_text",
        "target_language": "zh-CN",
    }
    first = client.post("/api/v1/literature/translation-jobs", json=payload)
    completed = _wait_for_job(service, "student-a", first.json()["job_id"])
    assert completed["status"] == "completed", completed
    assert completed["chunk_count"] > 1
    result_response = client.get(
        f"/api/v1/literature/translation-jobs/{completed['job_id']}/result"
    )
    assert result_response.status_code == 200
    assert result_response.json()["translated_text"] == completed["translated_text"]
    resumed = client.get(
        "/api/v1/literature/translation-jobs/resume",
        params={
            "paper_id": "paper-1",
            "job_id": completed["job_id"],
        },
    )
    assert resumed.json()["status"] == "completed"
    assert resumed.json()["translated_text"] == completed["translated_text"]
    translated = completed["translated_text"]
    assert translated.find("第0段译文") < translated.find("第9段译文")
    assert translated.find("第9段译文") < translated.find("第17段译文")
    calls_after_first = long_client.calls

    cached = client.post("/api/v1/literature/translation-jobs", json=payload)
    assert cached.json()["status"] == "completed"
    assert cached.json()["from_cache"] is True
    assert long_client.calls == calls_after_first

    forced = client.post(
        "/api/v1/literature/translation-jobs",
        json={**payload, "force": True},
    )
    forced_completed = _wait_for_job(
        service,
        "student-a",
        forced.json()["job_id"],
    )
    assert forced_completed["status"] == "completed"
    assert long_client.calls > calls_after_first


def test_translation_quality_rejects_empty_truncation_and_repetition() -> None:
    from app.literature.ai import translation_quality_problems

    source = "Important evidence [1]. " + ("Detailed result sentence. " * 100)
    assert "translation_empty" in translation_quality_problems(source, "")
    assert "translation_probably_truncated" in translation_quality_problems(
        source,
        "短。",
    )
    repeated = "这是异常重复的译文句子，不应被保存。" * 20
    assert any(
        item.startswith("translation_repeated_sentence:")
        for item in translation_quality_problems(source, repeated)
    )
    assert "translation_citation_markers_missing" in (
        translation_quality_problems(source, "结果完整但引用被删除。" * 40)
    )
    natural_source = (
        "The proposed encoder preserves citation [12] and computes "
        "$z = Wx + b$. Experiment results are reported in Table 2."
    )
    natural_translation = (
        "所提出的编码器保留引用 [12]，并计算 $z = Wx + b$。"
        "实验结果见表 2。"
    )
    assert translation_quality_problems(
        natural_source,
        natural_translation,
    ) == []


def _make_layout_pdf() -> bytes:
    from PIL import Image
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    pdf.setFont("Helvetica-Bold", 18)
    pdf.drawCentredString(306, 750, "Cross Column Evidence Paper")
    pdf.setFont("Helvetica", 10)
    pdf.drawString(50, 710, "Abstract")
    pdf.drawString(50, 694, "This study evaluates a traceable retrieval method.")
    for index in range(8):
        pdf.drawString(
            50,
            660 - index * 16,
            f"LEFT-{index} left column method evidence [1].",
        )
        pdf.drawString(
            330,
            660 - index * 16,
            f"RIGHT-{index} right column result 0.{80 - index}.",
        )
    pdf.setFont("Helvetica-Bold", 12)
    pdf.drawCentredString(306, 490, "Cross Column Results")
    pdf.setFont("Helvetica", 10)
    pdf.drawString(50, 460, "Table 1 Ablation results")
    pdf.drawString(50, 440, "Model")
    pdf.drawString(180, 440, "Accuracy")
    pdf.drawString(330, 440, "Latency")
    pdf.drawString(500, 440, "Notes")
    pdf.drawString(50, 424, "Full")
    pdf.drawString(180, 424, "0.91")
    pdf.drawString(330, 424, "12")
    pdf.drawString(500, 424, "Ours")
    pdf.drawString(50, 408, "No retrieval")
    pdf.drawString(180, 408, "0.74")
    pdf.drawString(330, 408, "8")
    pdf.drawString(500, 408, "Ablation")
    pdf.drawString(50, 390, "Note: Ablation removes retrieval at inference.")
    pdf.drawString(50, 360, "E = mc^2 + sum(x_i)")
    image = Image.new("RGB", (180, 90), "white")
    image_buffer = io.BytesIO()
    image.save(image_buffer, "PNG")
    image_buffer.seek(0)
    pdf.drawImage(
        ImageReader(image_buffer),
        96,
        210,
        width=420,
        height=130,
    )
    pdf.drawCentredString(
        306,
        190,
        "Figure 1. (a) Encoder module (b) Decoder module",
    )
    pdf.drawString(
        50,
        150,
        "As shown in Figure 1, AFTER-IMAGE final discussion paragraph.",
    )
    pdf.save()
    return buffer.getvalue()


def test_layout_pdf_preserves_columns_order_tables_formulas_and_images(
    literature_client,
) -> None:
    client, _, _ = literature_client
    content = _make_layout_pdf()
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "layout-paper.pdf",
            "content_base64": base64.b64encode(content).decode(),
        },
    )
    assert imported.status_code == 200, imported.json()
    paper_id = imported.json()["paper"]["paper_id"]
    document = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    assert document["available"] is True
    page = document["layout"]["pages"][0]
    page_text = page["text"]
    assert page["page_width"] > 0
    assert page["page_height"] > 0
    assert page["layout_info"]["detected_column_count"] >= 2
    assert page["quality"]["block_count"] == len(page["blocks"])
    allowed_types = {
        "heading",
        "paragraph",
        "image",
        "caption",
        "table",
        "equation",
        "header",
        "footer",
        "page_number",
        "list",
        "reference",
        "unknown",
    }
    assert {block["type"] for block in page["blocks"]} <= allowed_types
    assert all(block.get("column") for block in page["blocks"])
    assert all(0 <= block.get("confidence", 0) <= 1 for block in page["blocks"])
    assert page_text.index("LEFT-0") < page_text.index("LEFT-7")
    assert page_text.index("LEFT-7") < page_text.index("RIGHT-0")
    assert page_text.index("RIGHT-0") < page_text.index("RIGHT-7")
    table_block = next(
        block for block in page["blocks"] if block["type"] == "table"
    )
    equation_block = next(
        block for block in page["blocks"] if block["type"] == "equation"
    )
    assert table_block["n_rows"] >= 2
    assert table_block["n_cols"] >= 2
    assert table_block["column"] == "full"
    assert table_block["header"]
    assert table_block["header_cells"]
    assert table_block["cells"][0]["row"] == 0
    assert table_block["cells"][0]["column"] == 0
    assert "<table>" in table_block["html"]
    assert any("Ablation removes" in note for note in table_block["table_notes"])
    assert equation_block["source_bbox"] == equation_block["bbox"]
    assert equation_block["needs_review"] is True
    image_blocks = [
        block for block in page["blocks"] if block["type"] == "image"
    ]
    assert document["image_count"] == len(document["images"])
    caption_blocks = [
        block for block in page["blocks"] if block["type"] == "caption"
    ]
    assert image_blocks and caption_blocks
    linked_caption = next(
        block
        for block in caption_blocks
        if block["block_id"] == image_blocks[0]["caption_block_id"]
    )
    assert image_blocks[0]["caption_text"].startswith("Figure 1")
    assert linked_caption["target_block_id"] == image_blocks[0]["block_id"]
    assert image_blocks[0]["image_id"]
    assert image_blocks[0]["paper_id"] == paper_id
    assert image_blocks[0]["image_id"].startswith(f"{paper_id}_p1_figure_1")
    assert image_blocks[0]["page_number"] == 1
    assert image_blocks[0]["source_type"] == "pdf"
    assert image_blocks[0]["original_page_url"].endswith("#page=1")
    assert image_blocks[0]["width"] > 0
    assert image_blocks[0]["height"] > 0
    assert abs(image_blocks[0]["bbox"][0] - 96) < 0.5
    assert abs(image_blocks[0]["bbox"][1] - 210) < 0.5
    assert abs(image_blocks[0]["bbox"][2] - 516) < 0.5
    assert abs(image_blocks[0]["bbox"][3] - 340) < 0.5
    assert image_blocks[0]["figure_number"] == "Figure 1"
    assert len(image_blocks[0]["subfigures"]) == 2
    assert all(
        subfigure["parent_image_id"] == image_blocks[0]["image_id"]
        for subfigure in image_blocks[0]["subfigures"]
    )
    assert image_blocks[0]["text_references"]
    assert image_blocks[0]["related_text"]
    assert document["images"][0]["reading_order"] == image_blocks[0]["reading_order"]
    assert page_text.index("Figure 1") < page_text.index("AFTER-IMAGE")
    assert all("bbox" in block for block in page["blocks"])
    assert all(block["reading_order"] == index for index, block in enumerate(page["blocks"]))

    original = client.get(
        f"/api/v1/literature/papers/{paper_id}/original"
    )
    asset = client.get(image_blocks[0]["asset_url"])
    assert original.status_code == 200
    assert original.headers["content-type"].startswith("application/pdf")
    assert asset.status_code == 200
    assert asset.headers["content-type"].startswith("image/")
    assert hashlib.sha256(asset.content).hexdigest() == image_blocks[0][
        "content_sha256"
    ]


def test_three_column_pdf_and_multiple_images_keep_page_order(
    literature_client,
) -> None:
    from PIL import Image
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    client, _, _ = literature_client
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    pdf.setFont("Helvetica-Bold", 18)
    pdf.drawCentredString(306, 750, "Three Column Multi Figure Study")
    pdf.setFont("Helvetica", 9)
    for index in range(6):
        pdf.drawString(30, 700 - index * 15, f"COL1-{index} first method text.")
        pdf.drawString(220, 700 - index * 15, f"COL2-{index} second result text.")
        pdf.drawString(410, 700 - index * 15, f"COL3-{index} third notes text.")
    for image_index, color in enumerate(("red", "blue"), start=1):
        image_buffer = io.BytesIO()
        Image.new("RGB", (120, 60), color).save(image_buffer, "PNG")
        image_buffer.seek(0)
        top = 520 - image_index * 160
        pdf.drawImage(
            ImageReader(image_buffer),
            150,
            top,
            width=300,
            height=90,
        )
        pdf.drawCentredString(306, top - 15, f"Figure {image_index} Visible result")
    pdf.save()
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "three-column.pdf",
            "content_base64": base64.b64encode(buffer.getvalue()).decode(),
        },
    )
    paper_id = imported.json()["paper"]["paper_id"]
    document = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    page = document["layout"]["pages"][0]
    assert page["layout"] in {"three_column", "multi_column", "mixed"}
    assert page["text"].index("COL1-5") < page["text"].index("COL2-0")
    assert page["text"].index("COL2-5") < page["text"].index("COL3-0")
    images = [block for block in page["blocks"] if block["type"] == "image"]
    assert len(images) == 2
    assert len({block["asset_id"] for block in images}) == 2
    assert all(block["asset_url"] for block in images)
    assert [block["reading_order"] for block in page["blocks"]] == list(
        range(len(page["blocks"]))
    )


def test_pdf_duplicate_image_bytes_are_stored_once_with_unique_occurrences(
    literature_client,
) -> None:
    from PIL import Image, ImageDraw
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    client, _, _ = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    image = Image.new("RGB", (200, 100), "white")
    ImageDraw.Draw(image).rectangle((10, 10, 190, 90), outline="black")
    ImageDraw.Draw(image).text((30, 40), "Repeated figure", fill="black")
    image_buffer = io.BytesIO()
    image.save(image_buffer, "PNG")
    image_buffer.seek(0)
    pdf_buffer = io.BytesIO()
    pdf = canvas.Canvas(pdf_buffer, pagesize=letter)
    pdf.drawImage(ImageReader(image_buffer), 60, 500, width=220, height=110)
    image_buffer.seek(0)
    pdf.drawImage(ImageReader(image_buffer), 320, 500, width=220, height=110)
    pdf.save()
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "duplicate-images.pdf",
            "content_base64": base64.b64encode(pdf_buffer.getvalue()).decode(),
        },
    )
    paper_id = imported.json()["paper"]["paper_id"]
    document = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    images = [
        block
        for page in document["layout"]["pages"]
        for block in page["blocks"]
        if block["type"] == "image"
    ]
    assert len(images) == 2
    assert images[0]["asset_id"] == images[1]["asset_id"]
    assert images[0]["image_id"] != images[1]["image_id"]
    image_assets = [
        asset
        for asset in document["assets"].values()
        if asset["kind"] == "image"
    ]
    assert len(image_assets) == 1
    queued = client.post(
        f"/api/v1/literature/papers/{paper_id}/images/analyze"
    ).json()
    assert queued["queued"] == 2
    _wait_for_image_analysis(client, paper_id)
    vision_calls = [
        call
        for call in service.ai.client.calls
        if call["purpose"] == "literature_image_analysis"
    ]
    assert len(vision_calls) == 1
    analyzed_images = client.get(
        f"/api/v1/literature/papers/{paper_id}/images"
    ).json()["items"]
    assert all(item["vision_status"] == "completed" for item in analyzed_images)


def test_pdf_decorative_image_is_preserved_but_marked(
    literature_client,
) -> None:
    from PIL import Image
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    client, _, _ = literature_client
    logo = Image.new("RGB", (18, 18), "#2b6977")
    logo_buffer = io.BytesIO()
    logo.save(logo_buffer, "PNG")
    logo_buffer.seek(0)
    pdf_buffer = io.BytesIO()
    pdf = canvas.Canvas(pdf_buffer, pagesize=letter)
    pdf.drawString(60, 700, "Body text remains available.")
    pdf.drawImage(ImageReader(logo_buffer), 520, 760, width=24, height=24)
    pdf.save()
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "decorative-logo.pdf",
            "content_base64": base64.b64encode(pdf_buffer.getvalue()).decode(),
        },
    )
    paper_id = imported.json()["paper"]["paper_id"]
    document = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    image_block = next(
        block
        for block in document["layout"]["pages"][0]["blocks"]
        if block["type"] == "image"
    )
    assert image_block["is_decorative"] is True
    assert image_block["image_role"] == "header_decoration"
    assert image_block["visible_in_reading"] is False
    assert image_block["image_path"]
    queued = client.post(
        f"/api/v1/literature/papers/{paper_id}/images/analyze"
    ).json()
    assert queued["queued"] == 0


def test_figure_caption_is_matched_even_when_body_text_lies_between(
    literature_client,
) -> None:
    from PIL import Image, ImageDraw
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    client, _, _ = literature_client
    image = Image.new("RGB", (300, 120), "white")
    drawing = ImageDraw.Draw(image)
    drawing.rectangle((10, 15, 140, 100), outline="black")
    drawing.rectangle((165, 15, 290, 100), outline="black")
    image_buffer = io.BytesIO()
    image.save(image_buffer, "PNG")
    image_buffer.seek(0)
    pdf_buffer = io.BytesIO()
    pdf = canvas.Canvas(pdf_buffer, pagesize=letter)
    pdf.drawImage(ImageReader(image_buffer), 100, 500, width=400, height=160)
    pdf.drawString(
        60,
        470,
        "This body paragraph explains visible changes but is not a caption.",
    )
    pdf.drawCentredString(306, 445, "Figure 3. Separated architecture caption")
    pdf.drawString(60, 410, "As shown in Figure 3, the method has two stages.")
    pdf.save()
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "separated-caption.pdf",
            "content_base64": base64.b64encode(pdf_buffer.getvalue()).decode(),
        },
    )
    paper_id = imported.json()["paper"]["paper_id"]
    document = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    page = document["layout"]["pages"][0]
    image_block = next(
        block for block in page["blocks"] if block["type"] == "image"
    )
    captions = [
        block for block in page["blocks"] if block["type"] == "caption"
    ]
    assert image_block["caption"] == "Figure 3. Separated architecture caption"
    assert captions[0]["caption_number"] == "3"
    assert image_block["figure_number"] == "Figure 3"
    assert image_block["text_references"]
    assert "This body paragraph" not in image_block["caption"]


def test_unequal_two_column_pdf_reads_complete_left_then_right(
    literature_client,
) -> None:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    client, _, _ = literature_client
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    pdf.setFont("Helvetica-Bold", 17)
    pdf.drawCentredString(306, 755, "Unequal Column Layout")
    pdf.setFont("Helvetica", 9)
    for index in range(10):
        pdf.drawString(
            36,
            710 - index * 18,
            f"LEFT-{index} narrow column evidence.",
        )
        pdf.drawString(
            300,
            710 - index * 18,
            f"RIGHT-{index} wider column result and discussion.",
        )
    pdf.save()
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "unequal-columns.pdf",
            "content_base64": base64.b64encode(buffer.getvalue()).decode(),
        },
    )
    paper_id = imported.json()["paper"]["paper_id"]
    document = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    page = document["layout"]["pages"][0]
    assert page["layout"] in {"two_column", "mixed"}
    assert page["text"].index("LEFT-0") < page["text"].index("LEFT-9")
    assert page["text"].index("LEFT-9") < page["text"].index("RIGHT-0")
    assert page["text"].index("RIGHT-0") < page["text"].index("RIGHT-9")
    column_blocks = [
        block for block in page["blocks"] if block["type"] == "paragraph"
    ]
    assert any(block["column"] == "left" for block in column_blocks)
    assert any(block["column"] == "right" for block in column_blocks)
    left_bounds = next(
        item
        for item in page["layout_info"]["column_bounds"]
        if item["column"] == "left"
    )
    right_bounds = next(
        item
        for item in page["layout_info"]["column_bounds"]
        if item["column"] == "right"
    )
    assert (left_bounds["x1"] - left_bounds["x0"]) < (
        right_bounds["x1"] - right_bounds["x0"]
    )
    assert page["quality"]["reading_order_anomaly"] is False


def test_formula_dense_pdf_preserves_equation_structures(
    literature_client,
) -> None:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    client, _, _ = literature_client
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    pdf.setFont("Helvetica", 11)
    formulas = [
        r"E = \sum_{i=1}^{n} x_i (1)",
        r"F(x) = \int_0^1 \frac{a}{b} dx (2)",
        r"A = [a b; c d] (3)",
        r"\alpha + \beta = \frac{1}{2} (4)",
    ]
    for index, formula in enumerate(formulas):
        pdf.drawString(70, 720 - index * 45, formula)
    pdf.drawString(
        70,
        540,
        "For each token, x_i denotes the learned representation.",
    )
    pdf.save()
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "formula-dense.pdf",
            "content_base64": base64.b64encode(buffer.getvalue()).decode(),
        },
    )
    paper_id = imported.json()["paper"]["paper_id"]
    document = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    page = document["layout"]["pages"][0]
    equations = [
        block for block in page["blocks"] if block["type"] == "equation"
    ]
    assert len(equations) >= 3
    assert any(block["has_sum"] for block in equations)
    assert any(block["has_integral"] for block in equations)
    assert any(block["has_fraction"] for block in equations)
    assert any(block["has_matrix"] or "[" in block["text"] for block in equations)
    assert any(block["equation_number"] for block in equations)
    assert all(block["source_bbox"] == block["bbox"] for block in equations)
    assert all(block["needs_review"] for block in equations)
    assert any(
        block.get("inline_formulas")
        for block in page["blocks"]
        if block["type"] == "paragraph"
    )
    assert page["quality"]["equation_count"] >= 3


def test_pymupdf_table_span_adapter_marks_merged_cells() -> None:
    from app.literature.documents import _pymupdf_table_spans

    cell = SimpleNamespace(bbox=(10, 20, 110, 40))
    table = SimpleNamespace(
        rows=[
            SimpleNamespace(cells=[cell, None]),
            SimpleNamespace(cells=[cell, cell]),
        ]
    )
    spans = _pymupdf_table_spans(table)
    assert any(item.get("merged_columns") == 1 for item in spans)
    assert sum(1 for item in spans if "bbox" in item) == 3


def test_multiline_formula_features_preserve_structure_flags() -> None:
    from app.literature.documents import _formula_features

    features = _formula_features(
        "\\begin{bmatrix}\na_{11} & a_{12} \\\\\n"
        "a_{21} & a_{22}\n\\end{bmatrix} = \\sum_i x_i (5)",
        [10, 20, 200, 80],
    )
    assert features["multi_line"] is True
    assert features["line_count"] >= 3
    assert features["has_matrix"] is True
    assert features["has_sum"] is True
    assert features["has_subscript_superscript"] is True
    assert features["equation_number"] == "5"


def test_page_quality_report_flags_reading_order_anomaly() -> None:
    from app.literature.documents import _page_quality_report

    page = {
        "page_number": 1,
        "page_width": 600,
        "page_height": 800,
        "text_layer": {"issues": []},
        "ocr": {"status": "not_required", "executed": False},
        "blocks": [
            {
                "block_id": "p1_b1",
                "type": "paragraph",
                "column": "left",
                "reading_order": 0,
                "confidence": 0.98,
                "text": "left first",
                "bbox": [20, 600, 280, 620],
            },
            {
                "block_id": "p1_b2",
                "type": "paragraph",
                "column": "right",
                "reading_order": 1,
                "confidence": 0.98,
                "text": "right early",
                "bbox": [320, 600, 580, 620],
            },
            {
                "block_id": "p1_b3",
                "type": "paragraph",
                "column": "left",
                "reading_order": 2,
                "confidence": 0.98,
                "text": "left late",
                "bbox": [20, 500, 280, 520],
            },
        ],
    }
    quality = _page_quality_report(page)
    assert quality["reading_order_anomaly"] is True
    assert "reading_order_anomaly" in quality["issues"]
    assert quality["requires_reparse"] is True


def test_chinese_english_mixed_pdf_keeps_unicode_text(
    literature_client,
) -> None:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    client, _, _ = literature_client
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    pdf.setFont("STSong-Light", 13)
    pdf.drawString(60, 730, "中文摘要：本文研究多模态检索与证据追踪。")
    pdf.setFont("Helvetica", 12)
    pdf.drawString(60, 700, "Abstract: Multimodal retrieval improves evidence tracing.")
    pdf.save()
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "bilingual.pdf",
            "content_base64": base64.b64encode(buffer.getvalue()).decode(),
        },
    )
    assert imported.status_code == 200, imported.json()
    paper_id = imported.json()["paper"]["paper_id"]
    document = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    page_text = document["layout"]["pages"][0]["text"]
    assert "中文摘要" in page_text
    assert "Multimodal retrieval" in page_text


def test_pdf_classifies_lists_references_and_page_numbers(
    literature_client,
) -> None:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    client, _, _ = literature_client
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(60, 740, "Introduction")
    pdf.setFont("Helvetica", 11)
    pdf.drawString(60, 700, "- First controlled experiment.")
    pdf.drawString(60, 680, "- Second controlled experiment.")
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(60, 620, "References")
    pdf.setFont("Helvetica", 10)
    pdf.drawString(60, 590, "[1] Smith, J. Evidence Paper. 2024.")
    pdf.drawCentredString(306, 30, "1")
    pdf.save()
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "semantic-blocks.pdf",
            "content_base64": base64.b64encode(buffer.getvalue()).decode(),
        },
    )
    paper_id = imported.json()["paper"]["paper_id"]
    document = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    blocks = document["layout"]["pages"][0]["blocks"]
    assert any(block["type"] == "list" for block in blocks)
    assert any(block["type"] == "reference" for block in blocks)
    assert any(block["type"] == "page_number" for block in blocks)
    assert any(block["type"] == "heading" for block in blocks)


def test_unparseable_pdf_keeps_original_page_available(
    literature_client,
) -> None:
    client, _, _ = literature_client
    malformed = b"%PDF-1.4\nthis is intentionally malformed\n%%EOF"
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "malformed.pdf",
            "content_base64": base64.b64encode(malformed).decode(),
        },
    )
    assert imported.status_code == 200, imported.json()
    paper_id = imported.json()["paper"]["paper_id"]
    document = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    assert document["layout"]["parse_failed"] is True
    assert document["layout"]["quality"]["status"] == "failed"
    assert document["layout"]["pages"][0]["blocks"][0]["type"] == "unknown"
    original = client.get(
        f"/api/v1/literature/papers/{paper_id}/original"
    )
    assert original.status_code == 200
    assert original.content == malformed


def test_repeated_headers_footers_and_page_numbers_are_identified(
    literature_client,
) -> None:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    client, _, _ = literature_client
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    for page_number in (1, 2):
        pdf.setFont("Helvetica", 8)
        pdf.drawString(50, 780, "NovaFlow Journal Header")
        pdf.setFont("Helvetica", 11)
        pdf.drawString(
            60,
            700,
            f"Body paragraph on page {page_number} with evidence.",
        )
        pdf.setFont("Helvetica", 8)
        pdf.drawString(260, 25, "Confidential footer")
        pdf.drawCentredString(306, 12, str(page_number))
        pdf.showPage()
    pdf.save()
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "marginalia.pdf",
            "content_base64": base64.b64encode(buffer.getvalue()).decode(),
        },
    )
    paper_id = imported.json()["paper"]["paper_id"]
    document = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    blocks = [
        block
        for page in document["layout"]["pages"]
        for block in page["blocks"]
    ]
    headers = [block for block in blocks if block["type"] == "header"]
    footers = [block for block in blocks if block["type"] == "footer"]
    page_numbers = [
        block for block in blocks if block["type"] == "page_number"
    ]
    assert len(headers) == 2
    assert len(footers) == 2
    assert len(page_numbers) == 2
    assert all(block.get("repeated_marginalia") for block in headers)
    assert all(block.get("repeated_marginalia") for block in footers)


def test_docx_embedded_image_stays_at_original_position(
    literature_client,
) -> None:
    from PIL import Image
    from docx import Document

    client, _, _ = literature_client
    image_buffer = io.BytesIO()
    Image.new("RGB", (120, 80), "navy").save(image_buffer, "PNG")
    image_buffer.seek(0)
    document = Document()
    document.add_paragraph("Before the original figure.")
    document.add_picture(image_buffer)
    document.add_paragraph("Figure 1 Embedded architecture")
    document.add_paragraph("After the original figure.")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Table model"
    table.cell(0, 1).paragraphs[0].add_run().add_picture(image_buffer)
    docx_buffer = io.BytesIO()
    document.save(docx_buffer)
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "embedded-image.docx",
            "content_base64": base64.b64encode(docx_buffer.getvalue()).decode(),
        },
    )
    assert imported.status_code == 200, imported.json()
    paper_id = imported.json()["paper"]["paper_id"]
    structured = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    blocks = structured["layout"]["pages"][0]["blocks"]
    types = [block["type"] for block in blocks]
    image_index = types.index("image")
    assert "Before the original figure." in blocks[image_index - 1]["text"]
    assert "After the original figure." in blocks[image_index + 2]["text"]
    assert blocks[image_index]["asset_url"]
    assert blocks[image_index]["placement"] == "inline"
    assert blocks[image_index]["relationship_id"]
    assert blocks[image_index]["image_id"]
    assert blocks[image_index]["source_type"] == "docx"
    assert blocks[image_index]["width"] == 120
    assert blocks[image_index]["height"] == 80
    table_block = next(
        block for block in blocks if block["type"] == "table"
    )
    assert table_block["rows"][0][1].startswith("⟦IMAGE:")
    assert len(table_block["cell_images"]) == 1
    assert table_block["cell_images"][0]["asset_id"]
    assert table_block["cell_images"][0]["image_id"]
    assert table_block["cell_images"][0]["image_id"] != blocks[image_index]["image_id"]
    assert (
        table_block["cell_images"][0]["asset_id"]
        == blocks[image_index]["asset_id"]
    )


def test_docx_floating_image_relationship_is_preserved(
    literature_client,
) -> None:
    from PIL import Image, ImageDraw
    from docx import Document
    from docx.oxml.ns import qn

    client, _, _ = literature_client
    image = Image.new("RGB", (140, 90), "white")
    ImageDraw.Draw(image).rectangle((8, 8, 130, 80), outline="black")
    ImageDraw.Draw(image).text((20, 35), "Floating", fill="black")
    image_buffer = io.BytesIO()
    image.save(image_buffer, "PNG")
    image_buffer.seek(0)
    document = Document()
    paragraph = document.add_paragraph("Floating figure follows this paragraph.")
    paragraph.add_run().add_picture(image_buffer)
    inline_nodes = paragraph._p.xpath(".//wp:inline")
    assert inline_nodes
    inline_nodes[0].tag = qn("wp:anchor")
    inline_nodes[0].set("behindDoc", "0")
    output = io.BytesIO()
    document.save(output)
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "floating-image.docx",
            "content_base64": base64.b64encode(output.getvalue()).decode(),
        },
    )
    assert imported.status_code == 200, imported.json()
    paper_id = imported.json()["paper"]["paper_id"]
    parsed = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    image_blocks = [
        block
        for block in parsed["layout"]["pages"][0]["blocks"]
        if block["type"] == "image"
    ]
    assert len(image_blocks) == 1
    assert image_blocks[0]["placement"] == "floating"
    assert image_blocks[0]["relationship_id"]
    assert parsed["images"][0]["image_id"] == image_blocks[0]["image_id"]


def test_scanned_pdf_is_retained_and_marked_for_ocr_when_engine_missing(
    literature_client,
) -> None:
    from PIL import Image, ImageDraw
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    client, _, _ = literature_client
    image = Image.new("RGB", (1000, 1300), "white")
    ImageDraw.Draw(image).text((80, 120), "Scanned evidence paper", fill="black")
    image_buffer = io.BytesIO()
    image.save(image_buffer, "PNG")
    image_buffer.seek(0)
    scanned = io.BytesIO()
    pdf = canvas.Canvas(scanned, pagesize=letter)
    pdf.drawImage(ImageReader(image_buffer), 0, 0, width=612, height=792)
    pdf.save()
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "scanned-paper.pdf",
            "content_base64": base64.b64encode(scanned.getvalue()).decode(),
        },
    )
    assert imported.status_code == 200, imported.json()
    paper_id = imported.json()["paper"]["paper_id"]
    document = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    assert document["layout"]["pages"][0]["ocr"]["status"] in {
        "unavailable",
        "low_confidence",
        "recognized",
    }
    quality = document["layout"]["pages"][0]["quality"]
    assert quality["block_count"] >= 1
    assert quality["image_count"] >= 1
    assert "status" in quality
    assert "low_confidence_blocks" in quality
    assert document["layout"]["quality"]["page_count"] == 1
    if not document["layout"]["ocr"]["available"]:
        assert "OCR" in imported.json()["paper"]["full_text"]
        assert document["layout"]["warnings"]
        assert document["asset_count"] >= 1


def test_low_confidence_ocr_page_can_be_reprocessed(
    literature_client,
    monkeypatch,
) -> None:
    import subprocess
    from PIL import Image, ImageDraw
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    client, _, _ = literature_client
    image = Image.new("RGB", (900, 1200), "white")
    ImageDraw.Draw(image).text((60, 90), "Scanned result", fill="black")
    image = image.rotate(
        3.5,
        resample=Image.Resampling.BICUBIC,
        fillcolor="white",
    )
    image_buffer = io.BytesIO()
    image.save(image_buffer, "PNG")
    image_buffer.seek(0)
    scanned = io.BytesIO()
    pdf = canvas.Canvas(scanned, pagesize=letter)
    pdf.drawImage(ImageReader(image_buffer), 0, 0, width=612, height=792)
    pdf.save()

    confidence = {"value": 35}
    calls = {"count": 0}

    def fake_run(*_args, **_kwargs):
        calls["count"] += 1
        header = (
            "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\t"
            "left\ttop\twidth\theight\tconf\ttext\n"
        )
        rows = "".join(
            f"5\t1\t0\t0\t{index}\t{index}\t{10 + index * 80}\t"
            f"{10 + index * 25}\t70\t20\t{confidence['value']}\t"
            f"Scanned{index} evidence{index}\n"
            for index in range(6)
        )
        return subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=(header + rows).encode(),
            stderr=b"",
        )

    monkeypatch.setattr(
        "app.literature.documents.shutil.which",
        lambda _name: "tesseract",
    )
    monkeypatch.setattr("app.literature.documents.subprocess.run", fake_run)
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "low-confidence-scan.pdf",
            "content_base64": base64.b64encode(scanned.getvalue()).decode(),
        },
    )
    assert imported.status_code == 200, imported.json()
    paper_id = imported.json()["paper"]["paper_id"]
    first = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    assert first["layout"]["pages"][0]["ocr"]["status"] == "low_confidence", (
        first["layout"].get("warnings"),
        first["layout"].get("parser"),
    )
    assert first["layout"]["ocr"]["requires_reprocess"] is True
    assert first["layout"]["pages"][0]["quality"]["requires_reparse"] is True
    preprocessing = first["layout"]["pages"][0]["ocr"]["preprocessing"]
    assert preprocessing["grayscale"] is True
    assert preprocessing["upscaled"] is True
    assert isinstance(preprocessing["deskew_angle"], float)

    confidence["value"] = 92
    retried = client.post(
        f"/api/v1/literature/papers/{paper_id}/ocr/retry",
        json={"page_numbers": [1]},
    )
    assert retried.status_code == 200, retried.json()
    refreshed = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    assert refreshed["layout"]["pages"][0]["ocr"]["status"] == "recognized"
    assert refreshed["layout"]["pages"][0]["ocr"]["confidence"] == 0.92
    assert refreshed["layout"]["pages"][0]["quality"]["status"] == "good"
    assert calls["count"] >= 2
    region = client.post(
        f"/api/v1/literature/papers/{paper_id}/pages/1/reparse",
        json={"bbox": [80, 500, 520, 720]},
    )
    assert region.status_code == 200, region.json()
    region_block = next(
        block
        for block in region.json()["page"]["blocks"]
        if block["source"] == "ocr_region"
    )
    assert region_block["source"] == "ocr_region"
    assert region_block["bbox"] == [80.0, 500.0, 520.0, 720.0]
    assert region_block["ocr_words"][0]["bbox"]
    assert region.json()["ocr"]["confidence"] == 0.92
    assert region.json()["page"]["quality"]["block_count"] >= 1
    full_reparse = client.post(
        f"/api/v1/literature/papers/{paper_id}/pages/1/reparse",
        json={"bbox": None},
    )
    assert full_reparse.status_code == 200, full_reparse.json()
    assert full_reparse.json()["page"]["ocr"]["status"] == "recognized"


def test_evidence_grounded_analysis_rejects_fabricated_baseline(
    literature_client,
) -> None:
    client, _, _ = literature_client
    source = (
        "Method\nWe combine dense retrieval with attributed generation.\n\n"
        "Results\nAccuracy improved from 0.74 to 0.91 in the reported experiment.\n"
    )
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "grounded-analysis.md",
            "content_base64": base64.b64encode(source.encode()).decode(),
        },
    )
    paper_id = imported.json()["paper"]["paper_id"]
    response = client.post(
        f"/api/v1/literature/papers/{paper_id}/analysis",
        json={"force": True},
    )
    assert response.status_code == 200, response.json()
    dimensions = response.json()["dimensions"]
    assert len(dimensions) == 15
    assert dimensions["ablations"]["status"] == "not_reported"
    assert dimensions["methods"]["status"] == "reported"
    assert dimensions["methods"]["evidence"][0]["evidence_id"].startswith("E")
    assert dimensions["results"]["statement_type"] == "experimental_result"
    assert dimensions["baselines"]["status"] == "not_reported"
    assert dimensions["baselines"]["evidence"] == []


def test_long_paper_analysis_is_split_across_evidence_batches(
    literature_client,
) -> None:
    client, _, _ = literature_client
    paragraphs = [
        "Method\n"
        + f"Batch {index}. We evaluate retrieval evidence with controlled samples. "
        + ("The method preserves citations. " * 150)
        for index in range(18)
    ]
    source = "\n\n".join(paragraphs)
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "long-paper.md",
            "content_base64": base64.b64encode(source.encode()).decode(),
        },
    )
    paper_id = imported.json()["paper"]["paper_id"]
    response = client.post(
        f"/api/v1/literature/papers/{paper_id}/analysis",
        json={"force": True},
    )
    assert response.status_code == 200
    assert response.json()["batch_count"] > 1
    assert response.json()["request_count"] > 1
    assert response.json()["dimensions"]["methods"]["status"] == "reported"


def test_decorative_pdf_images_are_filtered_without_losing_source_assets(
    literature_client,
) -> None:
    from PIL import Image, ImageDraw
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    client, _, _ = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()

    def image_buffer(
        size: tuple[int, int],
        label: str,
        *,
        fill: str = "white",
        outline: str = "black",
    ) -> io.BytesIO:
        image = Image.new("RGB", size, fill)
        drawing = ImageDraw.Draw(image)
        drawing.rectangle(
            (3, 3, size[0] - 4, size[1] - 4),
            outline=outline,
            width=2,
        )
        drawing.text((8, max(5, size[1] // 3)), label, fill=outline)
        output = io.BytesIO()
        image.save(output, "PNG")
        output.seek(0)
        return output

    logo = image_buffer((80, 24), "LOGO", fill="#e8f0ec")
    footer = image_buffer((120, 14), "footer line", fill="#f4f4f2")
    watermark = image_buffer((220, 90), "DRAFT WATERMARK", fill="#f1f5f2")
    architecture = image_buffer((280, 150), "Input  CNN  Attention  Output")
    chip = image_buffer((60, 58), "chip layer")
    chart = image_buffer((280, 150), "accuracy chart")

    pdf_buffer = io.BytesIO()
    pdf = canvas.Canvas(pdf_buffer, pagesize=letter)
    for page_number in range(1, 4):
        pdf.drawImage(ImageReader(logo), 485, 760, width=75, height=22)
        pdf.drawImage(ImageReader(footer), 30, 20, width=100, height=12)
        pdf.drawImage(ImageReader(watermark), 190, 350, width=220, height=90)
        if page_number == 1:
            pdf.drawString(60, 720, "Figure 1 shows the model architecture.")
            pdf.drawImage(
                ImageReader(architecture),
                150,
                480,
                width=280,
                height=150,
            )
            pdf.drawString(180, 462, "Figure 1. Overall model architecture.")
        elif page_number == 2:
            pdf.drawString(
                60,
                720,
                "Figure 2 highlights a small chip layer detail.",
            )
            pdf.drawImage(ImageReader(chip), 250, 520, width=60, height=58)
        else:
            pdf.drawString(
                60,
                720,
                "Figure 3 plots accuracy across experimental conditions.",
            )
            pdf.drawImage(
                ImageReader(chart),
                150,
                480,
                width=280,
                height=150,
            )
            pdf.drawString(180, 462, "Figure 3. Accuracy comparison chart.")
        pdf.showPage()
    pdf.save()

    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "phase9-decorative-images.pdf",
            "content_base64": base64.b64encode(pdf_buffer.getvalue()).decode(),
            "title": "Phase 9 Image Filtering",
        },
    )
    assert imported.status_code == 200, imported.json()
    paper_id = imported.json()["paper"]["paper_id"]
    document = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    report = document["image_filter"]
    assert report["version"] == "phase9-image-filter-v1"
    assert report["filtered_image_count"] >= 6
    assert report["visible_image_count"] >= 3
    assert document["hidden_image_count"] >= 6
    assert document["assets"], "Source image assets must remain available."

    visible_roles = {item["image_role"] for item in document["images"]}
    assert "diagram" in visible_roles
    assert "chart" in visible_roles
    assert "unknown" in visible_roles or "chip_structure" in visible_roles
    assert "logo" not in visible_roles
    assert "watermark" not in visible_roles

    blocks = [
        block
        for page in document["layout"]["pages"]
        for block in page["blocks"]
        if block.get("type") == "image"
    ]
    assert any(block["is_decorative"] for block in blocks)
    assert any(not block["is_decorative"] for block in blocks)
    assert all(
        block.get("image_filter_version") == "phase9-image-filter-v1"
        for block in blocks
    )

    queued = client.post(
        f"/api/v1/literature/papers/{paper_id}/images/analyze"
    )
    assert queued.status_code == 200, queued.json()
    assert queued.json()["queued"] >= 3
    _wait_for_image_analysis(client, paper_id)
    image_list = client.get(
        f"/api/v1/literature/papers/{paper_id}/images"
    ).json()
    assert image_list["hidden_count"] >= 6
    assert all(
        item["image_role"] not in {"logo", "watermark", "page_background"}
        for item in image_list["items"]
    )
    assert len(service.ai.vision_client.calls) >= 3


def test_image_description_is_linked_to_original_image(
    literature_client,
) -> None:
    from PIL import Image
    from docx import Document

    client, _, _ = literature_client
    image_buffer = io.BytesIO()
    image = Image.new("RGB", (160, 100), "white")
    from PIL import ImageDraw

    drawing = ImageDraw.Draw(image)
    drawing.rectangle((10, 20, 60, 70), fill="green")
    drawing.text((70, 35), "Encoder", fill="black")
    image.save(image_buffer, "PNG")
    image_buffer.seek(0)
    document = Document()
    document.add_picture(image_buffer)
    document.add_paragraph("Figure 1 Linked image")
    document.save(image_buffer := io.BytesIO())
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "image-analysis.docx",
            "content_base64": base64.b64encode(image_buffer.getvalue()).decode(),
        },
    )
    paper_id = imported.json()["paper"]["paper_id"]
    before = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    before_orders = {
        block["block_id"]: block["reading_order"]
        for block in before["layout"]["pages"][0]["blocks"]
    }
    analyzed = client.post(
        f"/api/v1/literature/papers/{paper_id}/images/analyze"
    )
    assert analyzed.status_code == 200, analyzed.json()
    assert analyzed.json()["queued"] == 1
    _wait_for_image_analysis(client, paper_id)
    document_payload = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    image_block = next(
        block
        for block in document_payload["layout"]["pages"][0]["blocks"]
        if block["type"] == "image"
    )
    after_orders = {
        block["block_id"]: block["reading_order"]
        for block in document_payload["layout"]["pages"][0]["blocks"]
    }
    assert after_orders == before_orders
    assert image_block["ai_description"]
    assert image_block["image_id"] in image_block["ai_evidence"]
    assert image_block["vision_status"] == "completed"
    assert document_payload["images"][0]["confidence"] == 0.86
    assert image_block["vision_analysis"]["connections"]
    for field in (
        "image_type",
        "main_content",
        "modules",
        "connections",
        "axes",
        "legends",
        "annotations",
        "key_data",
        "experiment_phenomenon",
        "method_relation",
        "body_relation",
        "unreadable",
        "confidence",
    ):
        assert field in image_block["vision_analysis"]
    analysis = client.post(
        f"/api/v1/literature/papers/{paper_id}/analysis",
        json={"force": True},
    )
    assert analysis.status_code == 200, analysis.json()
    dimensions = analysis.json()["dimensions"]
    assert dimensions["methods"]["status"] == "reported"
    assert dimensions["results"]["status"] == "not_reported"


def test_image_vision_cache_and_single_image_reanalysis(
    literature_client,
) -> None:
    from PIL import Image, ImageDraw
    from docx import Document

    client, _, _ = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    image = Image.new("RGB", (180, 110), "white")
    drawing = ImageDraw.Draw(image)
    drawing.rectangle((8, 8, 80, 100), outline="black")
    drawing.text((95, 45), "Pipeline", fill="black")
    image_buffer = io.BytesIO()
    image.save(image_buffer, "PNG")

    paper_ids = []
    for index in (1, 2):
        image_buffer.seek(0)
        document = Document()
        document.add_paragraph(f"Paper {index} introduces Figure 1.")
        document.add_picture(image_buffer)
        document.add_paragraph("Figure 1. Shared architecture.")
        output = io.BytesIO()
        document.save(output)
        imported = client.post(
            "/api/v1/literature/papers/import",
            json={
                "filename": f"cache-image-{index}.docx",
                "content_base64": base64.b64encode(output.getvalue()).decode(),
            },
        )
        paper_ids.append(imported.json()["paper"]["paper_id"])

    first = client.post(
        f"/api/v1/literature/papers/{paper_ids[0]}/images/analyze"
    ).json()
    assert first["queued"] == 1
    _wait_for_image_analysis(client, paper_ids[0])
    vision_calls = len(
        [
            call
            for call in service.ai.client.calls
            if call["purpose"] == "literature_image_analysis"
        ]
    )
    assert vision_calls == 1

    second = client.post(
        f"/api/v1/literature/papers/{paper_ids[1]}/images/analyze"
    ).json()
    assert second["cached"] == 1
    assert second["queued"] == 0
    second_images = client.get(
        f"/api/v1/literature/papers/{paper_ids[1]}/images"
    ).json()["items"]
    assert second_images[0]["vision_status"] == "completed"
    assert second_images[0]["vision_from_cache"] is True
    vision_calls = len(
        [
            call
            for call in service.ai.client.calls
            if call["purpose"] == "literature_image_analysis"
        ]
    )
    assert vision_calls == 1

    image_id = client.get(
        f"/api/v1/literature/papers/{paper_ids[0]}/images"
    ).json()["items"][0]["image_id"]
    forced = client.post(
        f"/api/v1/literature/papers/{paper_ids[0]}/images/{image_id}/analyze",
        json={"force": True},
    )
    assert forced.status_code == 200
    assert forced.json()["queued"] == 1
    _wait_for_image_analysis(client, paper_ids[0])
    vision_calls = len(
        [
            call
            for call in service.ai.client.calls
            if call["purpose"] == "literature_image_analysis"
        ]
    )
    assert vision_calls == 2


def test_image_vision_failure_does_not_break_document_reading(
    literature_client,
) -> None:
    from PIL import Image, ImageDraw
    from docx import Document

    client, _, _ = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    image = Image.new("RGB", (180, 110), "white")
    drawing = ImageDraw.Draw(image)
    drawing.rectangle((8, 8, 170, 100), outline="black")
    image_buffer = io.BytesIO()
    image.save(image_buffer, "PNG")
    image_buffer.seek(0)
    document = Document()
    document.add_picture(image_buffer)
    document.add_paragraph("Figure 1. Vision failure image")
    output = io.BytesIO()
    document.save(output)
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "vision-failure.docx",
            "content_base64": base64.b64encode(output.getvalue()).decode(),
        },
    )
    paper_id = imported.json()["paper"]["paper_id"]
    service.ai.vision_client = _FailingVisionClient()
    queued = client.post(
        f"/api/v1/literature/papers/{paper_id}/images/analyze"
    )
    assert queued.status_code == 200
    _wait_for_image_analysis(client, paper_id)
    document_payload = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    )
    assert document_payload.status_code == 200
    image_record = client.get(
        f"/api/v1/literature/papers/{paper_id}/images"
    ).json()["items"][0]
    assert image_record["vision_status"] == "failed"
    assert image_record["vision_error"]
    image_asset = client.get(image_record["image_path"])
    assert image_asset.status_code == 200


def test_image_list_and_assets_are_owner_isolated(
    literature_client,
) -> None:
    from PIL import Image, ImageDraw
    from docx import Document

    client, identity, _ = literature_client
    image = Image.new("RGB", (120, 80), "white")
    drawing = ImageDraw.Draw(image)
    drawing.line((5, 5, 110, 70), fill="black", width=3)
    image_buffer = io.BytesIO()
    image.save(image_buffer, "PNG")
    image_buffer.seek(0)
    document = Document()
    document.add_picture(image_buffer)
    document.add_paragraph("Figure 1. Private image")
    output = io.BytesIO()
    document.save(output)
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "private-image.docx",
            "content_base64": base64.b64encode(output.getvalue()).decode(),
        },
    )
    paper_id = imported.json()["paper"]["paper_id"]
    image_record = client.get(
        f"/api/v1/literature/papers/{paper_id}/images"
    ).json()["items"][0]
    identity["user"] = AuthUser(
        user_id="experience-anonymous",
        student_id="student-b",
    )
    assert client.get(
        f"/api/v1/literature/papers/{paper_id}/images"
    ).status_code == 404
    assert client.get(image_record["image_path"]).status_code == 404


def test_image_asset_lifecycle_removes_orphan_files_on_reparse(
    literature_client,
) -> None:
    from PIL import Image, ImageDraw
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    client, _, _ = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    image = Image.new("RGB", (180, 100), "white")
    ImageDraw.Draw(image).rectangle((10, 10, 170, 90), outline="black")
    image_buffer = io.BytesIO()
    image.save(image_buffer, "PNG")
    image_buffer.seek(0)
    pdf_buffer = io.BytesIO()
    pdf = canvas.Canvas(pdf_buffer, pagesize=letter)
    pdf.drawString(60, 700, "Lifecycle body text.")
    pdf.drawImage(ImageReader(image_buffer), 80, 400, width=300, height=160)
    pdf.save()
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "lifecycle.pdf",
            "content_base64": base64.b64encode(pdf_buffer.getvalue()).decode(),
        },
    )
    paper_id = imported.json()["paper"]["paper_id"]
    directory = service._document_directory("student-a", paper_id)
    orphan = directory / "orphan.tmp"
    orphan.write_bytes(b"orphan")
    reparsed = client.post(
        f"/api/v1/literature/papers/{paper_id}/pages/1/reparse",
        json={"bbox": None},
    )
    assert reparsed.status_code == 200, reparsed.json()
    assert not orphan.exists()
    assert client.get(
        f"/api/v1/literature/papers/{paper_id}/original"
    ).status_code == 200


def test_vision_image_is_downscaled_and_concurrency_is_bounded(
    literature_client,
) -> None:
    from PIL import Image

    client, _, database_path = literature_client
    service: LiteratureService = client.app.dependency_overrides[
        get_literature_service
    ]()
    image_path = database_path.parent / "large.png"
    Image.new("RGB", (3200, 1800), "white").save(image_path, "PNG")
    data_url = service._downscaled_image_data_url(
        image_path,
        "image/png",
    )
    encoded = data_url.split(",", 1)[1]
    with Image.open(io.BytesIO(base64.b64decode(encoded))) as image:
        assert max(image.size) <= 1800
    assert service._image_analysis_executor._max_workers == 2


def test_frontend_translation_polling_is_adaptive_and_bounded() -> None:
    import re

    root = Path(__file__).resolve().parents[1]
    script = (root / "static/features/literature/index.js").read_text(
        encoding="utf-8"
    )
    executable_script = re.sub(r"/\*.*?\*/", "", script, flags=re.DOTALL)
    assert "'retrying'" not in executable_script
    assert "'not_started'" not in executable_script
    assert "TRANSLATION_POLL_DELAYS_MS = [1000, 2000, 3000, 5000, 8000]" in script
    assert "TRANSLATION_MAX_WAIT_MS" in script
    assert "TRANSLATION_MAX_NETWORK_RETRIES = 3" in script
    assert "failures > TRANSLATION_MAX_NETWORK_RETRIES" in script
    assert "setInterval" not in script
    assert "runTranslationJob" in script
    assert "translationStorageKey" in script
    assert "localStorage" in script
    assert "/translation-jobs/resume?" in script
    assert "/result`" in script
    assert "translationStartPromise" in script
    assert "token !== translationPollGeneration" in script
    assert "handleTranslationOnline" in script
    assert "addEventListener('online'" in script
    assert "resumeTranslationTask" in script
    assert "data-retry-translation" in script
    assert "data-cancel-translation" in script
    assert "data-resume-translation" in script
    assert "translation-jobs" in script
    assert "data-reparse-page" in script
    assert "block.type === 'equation'" in script
    assert "page.quality" in script
    assert "renderReaderModeSwitch" in script
    assert "data-reader-mode=\"original\"" in script
    assert "data-open-image" in script
    assert "data-image-modal" in script
    assert "data-reanalyze-image" in script
    assert "original_page_url" in script
    assert "renderImageModal" in script
    assert "renderReaderModeSwitch" in script
    assert "startImageAnalysisPolling" in script
    assert "/images/resume" in script
    assert "/images/${encodeURIComponent(imageId)}/analyze" in script
    assert "renderDataHealth" in script
    assert "/data-health" in script
    assert "/export/workspace" in script
    assert "literature-page-reader" in script
    assert "data-annotation-tool" in script
    assert "data-highlight-color" in script
    assert "data-marker-width" in script
    assert "data-annotation-undo" in script
    assert "data-annotation-redo" in script
    assert "literature-pdf-annotation-layer" in script
    assert "getBoundingClientRect" in script
    assert "annotations/export.pdf" in script
    assert "activatePdfAnnotationTool" in script
    assert "state.readerMode = 'original'" not in script
    assert "data-structured-view" in script
    assert "literature-structured-annotation-stage" in script
    assert "data-bbox-origin" in script
    assert "reflowExtractedText" in script
    assert "structuredBlockStyle" in script
    assert script.count("renderPdfAnnotationLayer(page)") >= 2
    assert "data-structured-page" in script
    assert "is-layout-overflow" in script
    assert "structuredView: 'flow'" in script
    assert "literature-continuous-reader" in script
    assert "data-continuous-block-id" in script
    assert "continuous_flow" in script
    assert "selectionAnchorsForStage" in script
    assert "scheduleContinuousAnnotationRender" in script
    assert "STUDYFORGE_LITERATURE_TEXT_BASE_URL" in script
    assert "真实翻译模型尚未配置" in script
    assert "currentReadingTranslationSource" in script
    assert "handleDocumentPointerUp" in script
    assert "lostpointercapture" in script
    assert "data-toggle-reading-sidebar" in script
    assert "is-sidebar-collapsed" in script
    assert "const enteringFromOutside = state.mode !== 'reading'" in script
    assert "${state.readingTranslation ? `" in script

    stylesheet = (root / "static/styles/features/literature.css").read_text(
        encoding="utf-8"
    )
    assert ".literature-reading-layout.is-sidebar-collapsed" in stylesheet
    assert "grid-template-columns: minmax(0, 1fr) minmax(280px, 330px)" in stylesheet
    assert ".literature-reading-sidebar" in stylesheet
    assert "max-height: calc(100vh - 40px)" in stylesheet
    assert ".literature-structured-annotation-stage" in stylesheet
    assert ".literature-layout-positioned-block" in stylesheet
    assert "--block-font-size" in stylesheet
    assert ".literature-layout-pages.is-flow-view" in stylesheet
    assert ".literature-continuous-block" in stylesheet


def test_model_api_entry_works_with_or_without_main_shell() -> None:
    root = Path(__file__).resolve().parents[1]
    literature_script = (
        root / "static/features/literature/index.js"
    ).read_text(encoding="utf-8")
    main_script = (root / "static/app.js").read_text(encoding="utf-8")
    main_styles = (root / "static/styles.css").read_text(encoding="utf-8")
    literature_styles = (
        root / "static/styles/features/literature.css"
    ).read_text(encoding="utf-8")

    assert "data-open-model-settings" in literature_script
    assert "core()?.openModelSettings" in literature_script
    assert "data-model-settings-tab=\"literature-service\"" not in main_script
    assert "model-settings-layout" in main_script
    assert "deepseek-flash" in main_script
    assert "data-discover-models" in main_script
    assert ".model-settings-layout" in main_styles


def test_reader_exposes_five_ai_analysis_tabs() -> None:
    root = Path(__file__).resolve().parents[1]
    script = (root / "static/features/literature/index.js").read_text(
        encoding="utf-8"
    )
    styles = (
        root / "static/styles/features/literature.css"
    ).read_text(encoding="utf-8")
    for label in ("文章概览", "研究方法", "论述概览", "未来方向", "论文推荐"):
        assert label in script
    assert "renderPaperAnalysisV2" in script
    assert "data-analysis-tab" in script
    assert "data-regenerate-analysis" in script
    assert "data-reading-assist=\"analysis\"" in script
    assert "renderReadingAssistPanel" in script
    assert ".literature-analysis-tabs" in styles
    assert ".literature-assist-panel" in styles


def test_pdf_coordinate_normalization_handles_rotation_and_crop() -> None:
    from app.literature.documents import (
        _canonical_pdf_box,
        _clip_block_to_page,
        _flip_vertical_box,
    )

    source = [20, 30, 120, 80]
    assert _canonical_pdf_box(
        source,
        source_width=600,
        source_height=800,
        crop_left=10,
        crop_bottom=20,
    ) == [10, 10, 110, 60]
    assert _canonical_pdf_box(
        source,
        source_width=600,
        source_height=800,
        crop_left=10,
        crop_bottom=20,
        rotation=90,
    ) == [740, 10, 790, 110]
    assert _canonical_pdf_box(
        source,
        source_width=600,
        source_height=800,
        crop_left=10,
        crop_bottom=20,
        rotation=180,
    ) == [490, 740, 590, 790]
    assert _canonical_pdf_box(
        source,
        source_width=600,
        source_height=800,
        crop_left=10,
        crop_bottom=20,
        rotation=270,
    ) == [10, 490, 60, 590]
    assert _flip_vertical_box([10, 20, 110, 60], page_height=600) == [
        10,
        540,
        110,
        580,
    ]
    clipped = _clip_block_to_page(
        {"bbox": [20, -5, 700, 900]},
        page_width=612,
        page_height=792,
    )
    assert clipped["bbox"] == [20, 0, 612, 792]
    assert clipped["bbox_was_clipped"] is True


def test_pypdf_rotated_page_exposes_canonical_coordinates() -> None:
    from pypdf import PdfReader, PdfWriter
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    from app.literature.documents import _extract_pdf_pypdf

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    pdf.drawString(60, 700, "Rotated page text remains locatable.")
    pdf.showPage()
    pdf.save()

    reader = PdfReader(io.BytesIO(buffer.getvalue()))
    rotated = PdfWriter()
    page = reader.pages[0]
    page.rotate(90)
    rotated.add_page(page)
    rotated_bytes = io.BytesIO()
    rotated.write(rotated_bytes)

    _text, page_count, _title, layout, _assets = _extract_pdf_pypdf(
        rotated_bytes.getvalue()
    )
    parsed = layout["pages"][0]
    assert page_count == 1
    assert layout["bbox_origin"] == "bottom_left"
    assert layout["coordinate_schema_version"] == 2
    assert parsed["rotation"] == 90
    assert parsed["page_width"] == 792.0
    assert parsed["page_height"] == 612.0
    assert parsed["bbox_origin"] == "bottom_left"
    text_block = next(
        block
        for block in parsed["blocks"]
        if "Rotated page text" in str(block.get("text", ""))
    )
    x0, y0, x1, y1 = text_block["bbox"]
    assert 0 <= x0 < x1 <= parsed["page_width"]
    assert 0 <= y0 < y1 <= parsed["page_height"]


def test_realistic_long_line_two_column_pdf_order_and_legacy_routes(
    literature_client,
) -> None:
    import os
    import re

    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    client, _, _ = literature_client
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter
    pdf.setFont("Helvetica-Bold", 18)
    pdf.drawCentredString(
        width / 2,
        height - 60,
        "Realistic Long-Line Two-Column Paper",
    )
    pdf.setFont("Helvetica", 10)
    left = [
        "L1: This complete left-column line is intentionally long enough to exceed a naive estimated full-page width.",
        "L2: A realistic parser must keep this second left paragraph line in the same reading column.",
        "L3: Every left sentence must appear before any right-column content in the reconstructed text.",
        "L4: Short synthetic labels did not expose the production width-estimation failure.",
    ]
    right = [
        "R1: This right-column paragraph must begin only after the complete left column is finished.",
        "R2: A width estimate based only on character count can incorrectly turn this line into a full-width title.",
        "R3: The page geometry should produce a left-to-right column transition exactly once.",
        "R4: This last right line must remain after all three preceding right-column lines.",
    ]
    for index, text in enumerate(left):
        pdf.drawString(54, height - 105 - index * 18, text)
    for index, text in enumerate(right):
        pdf.drawString(320, height - 105 - index * 18, text)
    pdf.setFont("Helvetica-Bold", 12)
    pdf.drawString(54, height - 235, "3. Cross-column discussion")
    pdf.setFont("Helvetica", 10)
    pdf.drawString(
        54,
        height - 255,
        "F1: This final full-width paragraph must follow both columns.",
    )
    pdf.showPage()
    pdf.save()

    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "realistic-two-column.pdf",
            "content_base64": base64.b64encode(buffer.getvalue()).decode(),
            "doi": "10.1000/realistic-layout",
        },
    )
    assert imported.status_code == 200, imported.json()
    paper_id = imported.json()["paper"]["paper_id"]
    assert imported.json()["paper"]["doi"] == "10.1000/realistic-layout"
    document = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    page = document["layout"]["pages"][0]
    order = [
        token
        for block in page["blocks"]
        for token in re.findall(r"\b[LR]\d\b|\bF1\b", block.get("text", ""))
    ]
    assert order == [
        "L1",
        "L2",
        "L3",
        "L4",
        "R1",
        "R2",
        "R3",
        "R4",
        "F1",
    ]
    assert page["layout"] in {"two_column", "mixed"}
    assert page["layout_info"]["detected_column_count"] >= 2
    assert page["render_url"].endswith("/pages/1")

    paper = client.get(
        f"/api/v1/literature/papers/{paper_id}"
    ).json()
    assert paper["page_render_available"] is True
    assert paper["rendered_page_count"] == 1

    partial = client.get(
        f"/api/v1/literature/papers/{paper_id}/file",
        headers={"Range": "bytes=0-15"},
    )
    assert partial.status_code == 206
    assert partial.headers["content-range"].startswith("bytes 0-15/")
    if os.name == "nt":
        rendered = client.get(
            f"/api/v1/literature/papers/{paper_id}/pages/1",
            params={"width": 640},
        )
        assert rendered.status_code == 200, rendered.text
        assert rendered.headers["content-type"] == "image/png"
        assert len(rendered.content) > 1000

    health = client.get("/api/v1/literature/data-health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"
    assert health.json()["portability"]["status"] == "available"
    assert health.json()["counts"]["documents"] >= 1

    exported = client.get("/api/v1/literature/export/workspace")
    assert exported.status_code == 200
    payload = exported.json()
    assert payload["manifest"]["format"] == "studyforge-literature-workspace"
    assert payload["manifest"]["record_counts"]["documents"] >= 1
    document_export = next(
        item
        for item in payload["data"]["documents"]
        if item["paper_id"] == paper_id
    )
    assert document_export["layout"]["pages"]
    assert document_export["original_file"]["content_base64"]


def test_pdf_annotations_persist_export_and_are_owner_scoped(
    literature_client,
) -> None:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    client, identity, database_path = literature_client
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    pdf.drawString(72, 740, "Annotated Reading Paper")
    pdf.drawString(72, 710, "The selected result is visible on this page.")
    pdf.showPage()
    pdf.save()
    imported = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "annotation-paper.pdf",
            "content_base64": base64.b64encode(buffer.getvalue()).decode(),
            "doi": "10.1000/annotation-paper",
        },
    )
    assert imported.status_code == 200, imported.json()
    paper_id = imported.json()["paper"]["paper_id"]
    highlight_id = "pdfann-test-highlight"
    marker_id = "pdfann-test-marker"
    continuous_highlight_id = "pdfann-test-continuous"
    document = client.get(
        f"/api/v1/literature/papers/{paper_id}/document"
    ).json()
    continuous_block = next(
        block
        for block in document["layout"]["pages"][0]["blocks"]
        if block["type"] == "paragraph"
    )
    highlight = client.post(
        f"/api/v1/literature/papers/{paper_id}/annotations",
        json={
            "annotation_id": highlight_id,
            "annotation_type": "highlight",
            "page_number": 1,
            "color": "orange",
            "stroke_width": 2,
            "selected_text": "selected result",
            "rects": [
                {
                    "x": 0.12,
                    "y": 0.1,
                    "width": 0.34,
                    "height": 0.03,
                }
            ],
            "path": [],
        },
    )
    assert highlight.status_code == 200, highlight.json()
    marker = client.post(
        f"/api/v1/literature/papers/{paper_id}/annotations",
        json={
            "annotation_id": marker_id,
            "annotation_type": "marker",
            "page_number": 1,
            "color": "red",
            "stroke_width": 4,
            "rects": [],
            "path": [
                {"x": 0.2, "y": 0.2},
                {"x": 0.25, "y": 0.22},
                {"x": 0.3, "y": 0.2},
            ],
        },
    )
    assert marker.status_code == 200, marker.json()
    invalid_continuous = client.post(
        f"/api/v1/literature/papers/{paper_id}/annotations",
        json={
            "annotation_id": "pdfann-invalid-anchor",
            "annotation_type": "highlight",
            "page_number": 1,
            "color": "green",
            "stroke_width": 2,
            "selected_text": "selected result",
            "coordinate_space": "continuous_flow",
            "anchor": {},
            "rects": [
                {
                    "x": 0.1,
                    "y": 0.12,
                    "width": 0.42,
                    "height": 0.025,
                }
            ],
            "path": [],
        },
    )
    assert invalid_continuous.status_code == 400
    assert invalid_continuous.json()["code"] == "literature_invalid_input"
    continuous_highlight = client.post(
        f"/api/v1/literature/papers/{paper_id}/annotations",
        json={
            "annotation_id": continuous_highlight_id,
            "annotation_type": "highlight",
            "page_number": 1,
            "color": "green",
            "stroke_width": 2,
            "selected_text": "selected result",
            "coordinate_space": "continuous_flow",
            "anchor": {
                "version": 1,
                "space": "continuous_flow",
                "blocks": [
                    {
                        "block_id": continuous_block["block_id"],
                        "start": 4,
                        "end": 19,
                        "text": "selected result",
                    }
                ],
            },
            "rects": [
                {
                    "x": 0.1,
                    "y": 0.12,
                    "width": 0.42,
                    "height": 0.025,
                }
            ],
            "path": [],
        },
    )
    assert continuous_highlight.status_code == 200, continuous_highlight.json()
    assert continuous_highlight.json()["coordinate_space"] == "continuous_flow"
    assert continuous_highlight.json()["anchor"]["blocks"][0]["block_id"] == (
        continuous_block["block_id"]
    )
    listed = client.get(
        f"/api/v1/literature/papers/{paper_id}/annotations"
    ).json()
    assert listed["count"] == 3
    assert listed["coordinate_space_counts"] == {
        "pdf_page": 2,
        "continuous_flow": 1,
    }
    assert {item["annotation_type"] for item in listed["items"]} == {
        "highlight",
        "marker",
    }
    assert listed["pdf_export_available"] is True
    reopened_service = LiteratureService(LiteratureStore(database_path))
    reopened = reopened_service.pdf_annotations("student-a", paper_id)
    assert reopened["count"] == 3
    assert all(0 <= item["bbox"]["x"] <= 1 for item in reopened["items"])
    replacement = io.BytesIO()
    replacement_pdf = canvas.Canvas(replacement, pagesize=letter)
    replacement_pdf.drawString(72, 740, "Annotated Reading Paper - Revision 2")
    replacement_pdf.drawString(72, 710, "Updated source content for the same DOI.")
    replacement_pdf.showPage()
    replacement_pdf.save()
    replaced = client.post(
        "/api/v1/literature/papers/import",
        json={
            "filename": "annotation-paper-v2.pdf",
            "content_base64": base64.b64encode(replacement.getvalue()).decode(),
            "doi": "10.1000/annotation-paper",
        },
    )
    assert replaced.status_code == 200, replaced.json()
    assert replaced.json()["paper"]["paper_id"] == paper_id
    stale = client.get(
        f"/api/v1/literature/papers/{paper_id}/annotations"
    ).json()
    assert stale["count"] == 3
    assert all(item["source_changed"] for item in stale["items"])
    workspace = client.get("/api/v1/literature/export/workspace").json()
    assert len(workspace["data"]["pdf_annotations"]) == 3
    health = client.get("/api/v1/literature/data-health").json()
    assert health["counts"]["pdf_annotations"] == 3

    annotation_json = client.get(
        f"/api/v1/literature/papers/{paper_id}/annotations/export"
    )
    assert annotation_json.status_code == 200
    manifest = annotation_json.json()["manifest"]
    assert manifest["annotation_count"] == 3
    assert manifest["coordinate_space_counts"]["continuous_flow"] == 1
    assert manifest["pdf_composited_annotation_count"] == 2
    annotated_pdf = client.get(
        f"/api/v1/literature/papers/{paper_id}/annotations/export.pdf"
    )
    assert annotated_pdf.status_code == 200, annotated_pdf.text
    assert annotated_pdf.content.startswith(b"%PDF")
    assert len(annotated_pdf.content) > len(buffer.getvalue())
    original_after_export = client.get(
        f"/api/v1/literature/papers/{paper_id}/original"
    )
    assert original_after_export.content == replacement.getvalue()

    deleted = client.delete(
        f"/api/v1/literature/papers/{paper_id}/annotations/{marker_id}"
    )
    assert deleted.status_code == 200
    restored = client.post(
        f"/api/v1/literature/papers/{paper_id}/annotations",
        json={
            "annotation_id": marker_id,
            "annotation_type": "marker",
            "page_number": 1,
            "color": "red",
            "stroke_width": 4,
            "rects": [],
            "path": [
                {"x": 0.2, "y": 0.2},
                {"x": 0.3, "y": 0.2},
            ],
        },
    )
    assert restored.status_code == 200
    cleared = client.delete(
        f"/api/v1/literature/papers/{paper_id}/annotations",
        params={"page_number": 1},
    )
    assert cleared.status_code == 200
    assert cleared.json()["deleted_count"] == 3

    identity["user"] = AuthUser(
        user_id="another-owner",
        student_id="another-owner",
    )
    other_list = client.get(
        f"/api/v1/literature/papers/{paper_id}/annotations"
    )
    assert other_list.status_code == 404


def test_pdf_annotation_schema_v5_migrates_legacy_rows() -> None:
    import os
    import sqlite3

    test_root = (
        Path(__file__).resolve().parents[1]
        / ".test-artifacts"
        / f"annotation-migration-{uuid.uuid4().hex}"
    )
    os.makedirs(test_root, mode=0o777, exist_ok=True)
    database_path = test_root / "legacy-literature.db"
    with sqlite3.connect(database_path) as database:
        database.executescript(
            """
            CREATE TABLE literature_pdf_annotations (
                owner_id TEXT NOT NULL,
                annotation_id TEXT NOT NULL,
                paper_id TEXT NOT NULL,
                page_number INTEGER NOT NULL,
                annotation_type TEXT NOT NULL,
                color TEXT NOT NULL,
                stroke_width REAL NOT NULL DEFAULT 2,
                bbox_json TEXT NOT NULL DEFAULT '{}',
                rects_json TEXT NOT NULL DEFAULT '[]',
                path_json TEXT NOT NULL DEFAULT '[]',
                selected_text TEXT NOT NULL DEFAULT '',
                source_sha256 TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (owner_id, annotation_id)
            );
            INSERT INTO literature_pdf_annotations (
                owner_id, annotation_id, paper_id, page_number,
                annotation_type, color, stroke_width, bbox_json,
                rects_json, path_json, selected_text, source_sha256,
                created_at, updated_at
            ) VALUES (
                'student-a', 'pdfann-legacy-row', 'paper-1', 1,
                'highlight', 'yellow', 2,
                '{"x":0.1,"y":0.2,"width":0.3,"height":0.04}',
                '[{"x":0.1,"y":0.2,"width":0.3,"height":0.04}]',
                '[]', 'legacy selection', 'legacy-source',
                '2026-01-01T00:00:00+08:00',
                '2026-01-01T00:00:00+08:00'
            );
            PRAGMA user_version = 4;
            """
        )

    store = LiteratureStore(database_path)
    migrated = store.get_pdf_annotation("student-a", "pdfann-legacy-row")
    assert migrated is not None
    assert migrated["selected_text"] == "legacy selection"
    assert migrated["coordinate_space"] == "pdf_page"
    assert migrated["anchor"] == {}
    with sqlite3.connect(database_path) as database:
        assert database.execute("PRAGMA user_version").fetchone()[0] == 7
        columns = {
            row[1]
            for row in database.execute(
                "PRAGMA table_info(literature_pdf_annotations)"
            ).fetchall()
        }
    assert {"coordinate_space", "anchor_json"} <= columns
    assert (test_root / "legacy-literature.pre-v4.bak.db").is_file()


def test_seed_paper_is_removed_when_literature_schema_upgrades(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "literature.db"
    store = LiteratureStore(database_path)
    store.initialize_owner("student-a", seed=True)
    assert store.is_saved("student-a", "paper-1") is True
    with sqlite3.connect(database_path) as database:
        database.execute("PRAGMA user_version = 5")

    upgraded = LiteratureStore(database_path)

    assert upgraded.list_saved("student-a") == []
    assert upgraded.list_notes("student-a") == []


def test_model_configuration_api_masks_keys_and_tests_real_ocr(
    literature_client,
) -> None:
    import os

    client, _, _ = literature_client
    secret = "phase8-test-secret-key"
    try:
        initial = client.get("/api/v1/settings/models")
        assert initial.status_code == 200
        initial_payload = initial.json()
        assert initial_payload["provider_catalog"]["default_provider"] == "DeepSeek"
        assert initial_payload["provider_catalog"]["base_url"] == "https://api.deepseek.com"
        assert initial_payload["sections"]["text"]["model"] == "deepseek-flash"
        assert initial_payload["sections"]["vision"]["model"] == "deepseek-flash"
        text_saved = client.put(
            "/api/v1/settings/models/text",
            json={
                "provider": "custom",
                "base_url": "https://models.example.invalid/v1",
                "api_key": secret,
                "model": "phase8-text-model",
                "timeout_seconds": 30,
                "max_input_chars": 50_000,
                "enabled": True,
            },
        )
        vision_saved = client.put(
            "/api/v1/settings/models/vision",
            json={
                "provider": "custom",
                "base_url": "https://models.example.invalid/v1",
                "api_key": "phase8-vision-secret",
                "model": "phase8-vision-model",
                "timeout_seconds": 30,
                "max_input_chars": 50_000,
                "enabled": True,
            },
        )
        service: LiteratureService = client.app.dependency_overrides[
            get_literature_service
        ]()
        public = client.get("/api/v1/settings/models")

        assert text_saved.status_code == 200
        assert vision_saved.status_code == 200
        assert public.status_code == 200
        payload = public.json()
        serialized = json.dumps(payload)
        assert secret not in serialized
        assert "phase8-vision-secret" not in serialized
        assert payload["api_key_exposed"] is False
        assert payload["sections"]["text"]["configured"] is True
        assert payload["sections"]["text"]["model"] == "phase8-text-model"
        assert payload["sections"]["vision"]["model"] == "phase8-vision-model"
        assert payload["sections"]["text"]["key_masked"].startswith("pha")
        assert service.ai.model_name == "phase8-text-model"
        assert service.ai.vision_model_name == "phase8-vision-model"
        copied_vision = client.post(
            "/api/v1/settings/models/vision/use-text"
        )
        assert copied_vision.status_code == 200
        assert (
            copied_vision.json()["sections"]["vision"]["model"]
            == "phase8-text-model"
        )

        if os.name == "nt":
            ocr_test = client.post("/api/v1/settings/models/ocr/test")
            assert ocr_test.status_code == 200
            assert ocr_test.json()["real_call"] is True
            assert ocr_test.json()["text"]

        invalid = client.put(
            "/api/v1/settings/models/text",
            json={
                "provider": "custom",
                "base_url": "not-a-valid-url",
                "api_key": "",
                "model": "phase8-text-model",
                "timeout_seconds": 30,
                "max_input_chars": 50_000,
                "enabled": True,
            },
        )
        assert invalid.status_code == 400
        assert invalid.json()["detail"]["code"] == "invalid_model_base_url"

        unsupported_vision = client.put(
            "/api/v1/settings/models/vision",
            json={
                "provider": "DeepSeek",
                "base_url": "https://api.deepseek.com",
                "api_key": "",
                "model": "deepseek-v4-pro",
                "timeout_seconds": 30,
                "max_input_chars": 50_000,
                "enabled": True,
            },
        )
        assert unsupported_vision.status_code == 400
        assert (
            unsupported_vision.json()["detail"]["code"]
            == "vision_model_unsupported"
        )
    finally:
        client.delete("/api/v1/settings/models/text")
        client.delete("/api/v1/settings/models/vision")
