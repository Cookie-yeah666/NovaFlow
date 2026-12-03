"""End-to-end literature flow.

This API-level flow is runnable while the shared collaboration base is pending.
Once ``routes_literature`` and the literature feature are assembled into the
shared app, the same flow can be repeated through the browser.
"""

from __future__ import annotations

import base64
import json
import sys
import shutil
import uuid
from pathlib import Path
from types import SimpleNamespace

import httpx

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.api.routes_literature import get_literature_service, router
from app.auth.dependencies import get_current_user
from app.auth.models import AuthUser
from app.core.exceptions import CampusAgentError
from app.literature.ai import LiteratureAI
from app.literature.external import ExternalLiteratureClient
from app.literature.service import LiteratureService
from app.literature.store import LiteratureStore


class FakeE2EChatClient:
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
        if purpose == "literature_context_lookup":
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "term": "align",
                        "contextual_translation": "对齐",
                        "candidates": [
                            {"meaning": "对齐", "confidence": 0.9},
                            {"meaning": "排成直线", "confidence": 0.1},
                        ],
                    },
                    ensure_ascii=False,
                )
            )
        if purpose == "literature_related_papers":
            payload = json.loads(messages[-1]["content"])
            chosen = payload["candidates"][0]["paper_id"]
            return SimpleNamespace(
                text=json.dumps(
                    [
                        {
                            "paper_id": chosen,
                            "relation": "共享主题和方法。",
                            "confidence": 0.88,
                        }
                    ],
                    ensure_ascii=False,
                )
            )
        if purpose == "literature_review_outline":
            payload = json.loads(messages[-1]["content"])
            first_paper = payload["papers"][0]["paper_id"]
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "title": "E2E 文献综述提纲",
                        "sections": [
                            {
                                "heading": "证据",
                                "points": [
                                    {
                                        "text": "证据来自当前收藏论文。",
                                        "paper_ids": [first_paper],
                                    }
                                ],
                            }
                        ],
                        "gaps": ["需要更多样本"],
                    },
                    ensure_ascii=False,
                )
            )
        return SimpleNamespace(text="端到端测试译文。")


def run_literature_flow(database_path: Path) -> dict:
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

    def external_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.openalex.org"
        work = {
            "id": "https://openalex.org/W-E2E",
            "title": "External E2E Retrieval Paper",
            "publication_year": 2025,
            "authorships": [
                {"author": {"display_name": "E2E Author"}}
            ],
            "primary_location": {
                "source": {"display_name": "E2E Journal"},
                "landing_page_url": "https://example.org/e2e-external",
            },
            "cited_by_count": 3,
            "keywords": [{"display_name": "RAG"}],
            "referenced_works": ["https://openalex.org/W-REF"],
            "is_retracted": False,
        }
        if request.url.path.startswith("/works/"):
            return httpx.Response(200, json=work)
        filter_value = request.url.params.get("filter", "")
        if "openalex_id:" in filter_value:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            **work,
                            "id": "https://openalex.org/W-REF",
                            "title": "E2E Referenced Paper",
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={"results": [work]},
        )

    service = LiteratureService(
        LiteratureStore(database_path),
        ai=LiteratureAI(FakeE2EChatClient(), model_name="fake-e2e-model"),
        external=ExternalLiteratureClient(
            transport=httpx.MockTransport(external_handler)
        ),
    )
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: AuthUser(
        user_id="e2e-anonymous",
        student_id="e2e-student",
    )
    app.dependency_overrides[get_literature_service] = lambda: service

    with TestClient(app) as client:
        search = client.get(
            "/api/v1/literature/search",
            params={"q": "multimodal"},
        )
        assert search.status_code == 200
        paper_id = search.json()["items"][0]["paper_id"]
        saved = client.post(
            "/api/v1/literature/save",
            json={"paper_id": paper_id},
        )
        assert saved.json()["saved"] is True
        note = client.post(
            "/api/v1/literature/notes",
            json={
                "paper_id": paper_id,
                "section": "evidence",
                "content": "E2E：这条笔记只记录已核对的来源信息。",
            },
        )
        assert note.status_code == 200
        evidence = client.get("/api/v1/literature/evidence")
        payload = evidence.json()
        assert payload["papers"] >= 2
        assert payload["notes"] >= 2
        assert any(item["kind"] == "paper" and item["id"] == paper_id for item in payload["items"])
        assert any(
            item["kind"] == "paper_note" and item["id"] == note.json()["note_id"]
            for item in payload["items"]
        )
        local_source = (
            "Local Evidence Paper\n\n"
            "Abstract\nEducational retrieval evidence tracing.\n\n"
            "Method\nWe compare dense retrieval with attributed generation.\n\n"
            "Limitations\nThe corpus is small."
        )
        imported = client.post(
            "/api/v1/literature/papers/import",
            json={
                "filename": "e2e-local-paper.md",
                "content_base64": base64.b64encode(local_source.encode()).decode(),
                "title": "E2E Local Evidence Paper",
                "tags": ["RAG", "Evidence"],
                "domain": "教育人工智能 · 证据推理",
                "source_url": "https://example.org/e2e-local-paper",
            },
        )
        assert imported.status_code == 200
        local_paper_id = imported.json()["paper"]["paper_id"]
        reading = client.get(f"/api/v1/literature/papers/{local_paper_id}")
        related = client.get(
            f"/api/v1/literature/papers/{local_paper_id}/related"
        )
        highlight = client.post(
            f"/api/v1/literature/papers/{local_paper_id}/highlights",
            json={
                "quote": "Educational retrieval evidence tracing.",
                "color": "yellow",
                "note": "E2E 人工批注。",
            },
        )
        progress = client.put(
            f"/api/v1/literature/papers/{local_paper_id}/progress",
            json={"position_percent": 35, "anchor_text": "Method"},
        )
        citation = client.get(
            f"/api/v1/literature/papers/{local_paper_id}/citation",
            params={"format": "bibtex"},
        )
        external = client.get(
            "/api/v1/literature/search/external",
            params={"provider": "openalex", "q": "retrieval paper"},
        )
        external_saved = client.post(
            "/api/v1/literature/external/save",
            json=external.json()["items"][0],
        )
        external_paper_id = external_saved.json()["paper"]["paper_id"]
        graph = client.get(
            f"/api/v1/literature/papers/{external_paper_id}/citation-graph",
            params={"direction": "references"},
        )
        verification = client.get(
            f"/api/v1/literature/papers/{external_paper_id}/verification"
        )
        screening = client.put(
            f"/api/v1/literature/papers/{local_paper_id}/screening",
            json={"status": "included", "reason": "符合 E2E 综述主题"},
        )
        collection = client.post(
            "/api/v1/literature/collections",
            json={"name": "E2E 文献集合", "description": "流程测试"},
        )
        client.post(
            f"/api/v1/literature/collections/{collection.json()['collection_id']}/items",
            json={"paper_id": local_paper_id},
        )
        outline = client.post("/api/v1/literature/review/outline")
        csl = client.get("/api/v1/literature/export/csl-json")
        assert reading.json()["full_text"]
        assert reading.json()["limitation"] == "The corpus is small."
        assert highlight.status_code == 200
        assert progress.json()["position_percent"] == 35
        assert "@article{" in citation.json()["content"]
        assert related.json()["items"]
        assert related.json()["ai_status"] == "reranked", related.json()
        assert external_saved.status_code == 200
        assert external_saved.json()["paper"]["is_external"] is True
        assert graph.json()["items"][0]["title"] == "E2E Referenced Paper"
        assert verification.json()["status"] == "verified"
        assert screening.json()["status"] == "included"
        assert outline.json()["sections"][0]["heading"] == "证据"
        assert csl.json()
        translation = client.post(
            "/api/v1/literature/translate",
            json={
                "paper_id": paper_id,
                "source_text": "Multimodal representations align across modalities.",
                "scope": "full_text",
                "target_language": "zh-CN",
            },
        )
        lookup = client.post(
            "/api/v1/literature/lookup",
            json={
                "paper_id": paper_id,
                "selected_text": "align",
                "context": "The model aligns multimodal representations.",
            },
        )
        assert translation.status_code == 200
        assert translation.json()["translated_text"] == "端到端测试译文。"
        assert lookup.status_code == 200
        assert lookup.json()["candidates"][0]["meaning"] == "对齐"
        return {
            **payload,
            "translation": translation.json(),
            "lookup": lookup.json(),
            "local_paper": reading.json(),
            "related": related.json(),
            "external": external_saved.json(),
            "highlight": highlight.json(),
            "progress": progress.json(),
            "citation": citation.json(),
            "citation_graph": graph.json(),
            "verification": verification.json(),
            "screening": screening.json(),
            "collection": collection.json(),
            "outline": outline.json(),
            "csl": csl.json(),
        }


if __name__ == "__main__":
    test_root = Path.cwd() / ".test-artifacts" / f"literature-e2e-{uuid.uuid4().hex}"
    test_root.mkdir(parents=True)
    try:
        result = run_literature_flow(test_root / "literature.db")
        print(
            f"literature flow passed: papers={result['papers']} notes={result['notes']} "
            f"items={len(result['items'])} local={result['local_paper']['paper_id']} "
            f"related={result['related']['count']}"
        )
    finally:
        shutil.rmtree(test_root, ignore_errors=True)
        try:
            test_root.parent.rmdir()
        except OSError:
            pass
