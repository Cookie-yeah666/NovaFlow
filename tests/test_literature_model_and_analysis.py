from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from app.config import Settings
from app.literature.ai import LiteratureAI
from app.literature.errors import LiteratureAIConfigurationError
from app.literature.model_client import OpenAICompatibleChatClient
from app.literature.model_settings import ModelConfigStore
from app.literature.provider_catalog import (
    DEEPSEEK_BASE_URL,
    DEEPSEEK_REASONING_MODEL,
    catalog_payload,
    model_capabilities,
)
from app.literature.service import LiteratureService, _analysis_detail_views


def _analysis_response() -> str:
    dimensions = {
        key: {
            "status": "not_reported",
            "statement_type": "not_stated",
            "summary": "unreported",
            "evidence": [],
        }
        for key in (
            "background",
            "research_questions",
            "objectives",
            "gaps",
            "innovations",
            "methods",
            "algorithms_models",
            "data_sources",
            "experimental_design",
            "baselines",
            "metrics",
            "results",
            "ablations",
            "limitations",
            "future_work",
        )
    }
    dimensions["methods"] = {
        "status": "reported",
        "statement_type": "author_explicit",
        "summary": "The method fuses encoder and retrieval features.",
        "evidence": [
            {
                "evidence_id": "E0001",
                "quote": "The encoder output is fused with retrieved evidence.",
            }
        ],
        "details": {
            "fields": {
                "proposed_method": {
                    "claim": "The encoder output is fused with retrieved evidence.",
                    "evidence": [
                        {
                            "evidence_id": "E0001",
                            "quote": (
                                "The encoder output is fused with retrieved evidence."
                            ),
                        }
                    ],
                }
            },
            "modules": [
                {
                    "name": "Fusion module",
                    "input": "Encoder and retrieval features",
                    "output": "Fused representation",
                    "connection": "Concatenate then project",
                    "evidence": [
                        {
                            "evidence_id": "E0001",
                            "quote": (
                                "The encoder output is fused with retrieved evidence."
                            ),
                        }
                    ],
                }
            ],
            "equations": [],
        },
    }
    dimensions["experimental_design"] = {
        "status": "reported",
        "statement_type": "experimental_result",
        "summary": "Evaluation uses a 70/10/20 split.",
        "evidence": [
            {
                "evidence_id": "E0001",
                "quote": "The encoder output is fused with retrieved evidence.",
            }
        ],
        "details": {
            "fields": {
                "data_splits": {
                    "claims": [
                        {
                            "claim": "Data are divided into 70/10/20 splits.",
                            "evidence": [
                                {
                                    "evidence_id": "E0001",
                                    "quote": (
                                        "The encoder output is fused with "
                                        "retrieved evidence."
                                    ),
                                }
                            ],
                        }
                    ]
                }
            }
        },
    }
    return json.dumps({"dimensions": dimensions})


class _AnalysisClient:
    def __init__(self) -> None:
        self.calls = 0

    def chat(self, owner_id, messages, *, purpose, max_tokens=1600, timeout_seconds=120):
        del owner_id, messages, purpose, max_tokens, timeout_seconds
        self.calls += 1
        return {"text": _analysis_response()}


class _FigureClient:
    def __init__(self, response: dict) -> None:
        self.response = response
        self.calls = 0
        self.purposes: list[str] = []

    def chat(
        self,
        owner_id,
        messages,
        *,
        purpose,
        max_tokens=1600,
        timeout_seconds=120,
    ):
        del owner_id, messages, max_tokens, timeout_seconds
        self.calls += 1
        self.purposes.append(purpose)
        return {"text": json.dumps(self.response, ensure_ascii=False)}


def test_detailed_analysis_keeps_only_evidenced_claims() -> None:
    evidence = {
        "E0001": {
            "evidence_id": "E0001",
            "page_number": 3,
            "block_id": "p3_b2",
            "text": "The encoder output is fused with retrieved evidence.",
        }
    }
    ai = LiteratureAI(_AnalysisClient(), model_name="real-text-model")
    result = ai.analyze_paper(
        "owner",
        title="Fusion Paper",
        evidence_batches=[list(evidence.values())],
        evidence_lookup=evidence,
    )
    methods = result["dimensions"]["methods"]
    assert methods["details"]["fields"]["proposed_method"]["claim"]
    assert methods["details"]["modules"][0]["name"] == "Fusion module"

    method_overview, experiment_analysis = _analysis_detail_views(
        result["dimensions"]
    )
    assert method_overview["status"] == "reported"
    assert method_overview["modules"][0]["evidence"][0]["page_number"] == 3
    assert experiment_analysis["status"] == "reported"
    assert experiment_analysis["fields"][0]["label"] == "训练/验证/测试划分"


def test_figure_analysis_uses_independent_vision_client() -> None:
    text_client = _FigureClient(
        {"main_content": "This response must not be used for image analysis."}
    )
    vision_client = _FigureClient(
        {
            "image_type": "network architecture",
            "main_content": "The input is passed to an encoder and then a classifier.",
            "modules": ["Input", "Encoder", "Classifier"],
            "connections": [
                {
                    "from": "Input",
                    "to": "Encoder",
                    "relation": "feeds",
                    "direction": "left-to-right",
                }
            ],
            "axes": {"x": "", "y": "", "units": ""},
            "legends": [],
            "annotations": ["Input", "Encoder", "Classifier"],
            "key_data": [],
            "experiment_phenomenon": "",
            "method_relation": "The figure shows the paper's model pipeline.",
            "body_relation": "The body text explains the encoder.",
            "unreadable": [],
            "confidence": 0.91,
        }
    )
    ai = LiteratureAI(
        text_client,
        vision_client=vision_client,
        model_name="text-model",
        vision_model_name="vision-model",
    )

    result = ai.analyze_document_figure(
        "owner",
        image_data_url="data:image/png;base64,AAAA",
        page_number=2,
        caption="Figure 2. Model architecture.",
        figure_number="Figure 2",
        related_text="The encoder receives the input.",
        placement="embedded",
    )

    assert text_client.calls == 0
    assert vision_client.calls == 1
    assert vision_client.purposes == ["literature_image_analysis"]
    assert result["model"] == "vision-model"
    assert result["modules"] == ["Input", "Encoder", "Classifier"]
    assert result["confidence"] == 0.91


def test_figure_analysis_never_falls_back_to_text_client() -> None:
    text_client = _FigureClient(
        {"main_content": "This is not a valid vision response."}
    )
    ai = LiteratureAI(text_client, model_name="text-only-model")

    with pytest.raises(LiteratureAIConfigurationError):
        ai.analyze_document_figure(
            "owner",
            image_data_url="data:image/png;base64,AAAA",
            page_number=1,
            caption="Figure 1. Architecture.",
            figure_number="Figure 1",
            related_text="The figure shows the model.",
            placement="embedded",
        )

    assert text_client.calls == 0


def test_analysis_detail_rejects_quote_not_in_evidence() -> None:
    evidence = {
        "E0001": {
            "page_number": 1,
            "block_id": "p1_b1",
            "text": "The model contains two encoders.",
        }
    }
    candidate = {
        "status": "reported",
        "statement_type": "author_explicit",
        "summary": "Two encoders are used.",
        "evidence": [
            {
                "evidence_id": "E0001",
                "quote": "The model contains two encoders.",
            }
        ],
        "details": {
            "fields": {
                "proposed_method": {
                    "claim": "Three decoders are used.",
                    "evidence": [
                        {
                            "evidence_id": "E0001",
                            "quote": "Three decoders are used.",
                        }
                    ],
                }
            }
        },
    }
    cleaned = LiteratureAI._validate_analysis_dimension(
        "methods",
        candidate,
        evidence,
    )
    assert cleaned is not None
    assert "details" not in cleaned


def test_central_model_configuration_uses_openai_compatible_protocol() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["authorization"] = request.headers.get("authorization", "")
        body = json.loads(request.content)
        assert body["model"] == "text-model"
        assert body["messages"][0]["content"] == "hello"
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "world"}}]},
        )

    settings = Settings(
        _env_file=None,
        literature_text_base_url="https://models.example.invalid/v1",
        literature_text_api_key="sk-test-secret",
        literature_text_model="text-model",
        literature_vision_base_url="",
        literature_vision_api_key="",
        literature_vision_model="",
        literature_model_concurrency=1,
    )
    client = OpenAICompatibleChatClient.from_settings(
        settings,
        transport=httpx.MockTransport(handler),
    )
    result = client.chat(
        "owner",
        [{"role": "user", "content": "hello"}],
        purpose="literature_paper_analysis_batch",
    )
    assert result["text"] == "world"
    assert seen["url"] == "https://models.example.invalid/v1/chat/completions"
    assert seen["authorization"] == "Bearer sk-test-secret"
    public = json.dumps(client.public_status())
    assert "sk-test-secret" not in public


def test_deepseek_catalog_separates_text_and_vision_capabilities() -> None:
    catalog = catalog_payload()
    assert catalog["default_provider"] == "DeepSeek"
    assert catalog["base_url"] == DEEPSEEK_BASE_URL
    assert catalog["text_model"] == "deepseek-flash"
    assert catalog["vision_model"] == "deepseek-flash"
    assert catalog["documentation_network_verified"] is False

    flash = model_capabilities("deepseek-flash", provider="DeepSeek")
    pro = model_capabilities(
        DEEPSEEK_REASONING_MODEL,
        provider="DeepSeek",
    )
    assert flash["text_input"] is True
    assert flash["image_input"] is True
    assert pro["text_input"] is True
    assert pro["image_input"] is False
    assert pro["docs_verified"] is False


def test_openai_client_can_discover_provider_models() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://models.example.invalid/v1/models"
        assert request.headers["authorization"] == "Bearer sk-discovery"
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "deepseek-flash"},
                    {"id": "custom-text-model"},
                ]
            },
        )

    settings = Settings(
        _env_file=None,
        literature_text_base_url="https://models.example.invalid/v1",
        literature_text_api_key="sk-discovery",
        literature_text_model="deepseek-flash",
        literature_vision_base_url="",
        literature_vision_api_key="",
        literature_vision_model="",
    )
    client = OpenAICompatibleChatClient.from_settings(
        settings,
        transport=httpx.MockTransport(handler),
    )
    assert client.list_models() == [
        {"id": "deepseek-flash"},
        {"id": "custom-text-model"},
    ]


def test_local_env_supports_strict_real_preview_mode() -> None:
    import os
    import uuid

    test_root = (
        Path(__file__).resolve().parents[1]
        / ".test-artifacts"
        / f"literature-env-{uuid.uuid4().hex}"
    )
    os.makedirs(test_root, mode=0o777, exist_ok=True)
    env_path = test_root / ".env"
    env_path.write_text(
        "\n".join(
            [
                "STUDYFORGE_PREVIEW_AI_MODE=real",
                "STUDYFORGE_LITERATURE_TEXT_BASE_URL=https://models.example/v1",
                "STUDYFORGE_LITERATURE_TEXT_API_KEY=local-test-secret",
                "STUDYFORGE_LITERATURE_TEXT_MODEL=real-translation-model",
            ]
        ),
        encoding="utf-8",
    )
    settings = Settings(_env_file=env_path)
    assert settings.preview_ai_mode == "real"
    client = OpenAICompatibleChatClient.from_settings(settings)
    assert client.text.configured is True
    assert client.public_status()["text"]["model"] == "real-translation-model"
    assert "local-test-secret" not in json.dumps(client.public_status())


def test_model_config_store_uses_dpapi_and_masks_keys() -> None:
    import os
    import uuid

    test_root = (
        Path(__file__).resolve().parents[1]
        / ".test-artifacts"
        / f"model-config-{uuid.uuid4().hex}"
    )
    os.makedirs(test_root, mode=0o777, exist_ok=True)
    settings = Settings(
        _env_file=None,
        data_dir=test_root,
        literature_text_base_url="",
        literature_text_api_key="",
        literature_text_model="",
    )
    store = ModelConfigStore(settings)
    store.update_section(
        "text",
        {
            "provider": "custom",
            "base_url": "https://models.example/v1",
            "api_key": "secret-config-key",
            "model": "configured-model",
            "timeout_seconds": 45,
            "max_input_chars": 80_000,
            "enabled": True,
        },
    )
    effective = store.effective("text")
    assert effective["source"] == "user_config"
    assert effective["model"] == "configured-model"
    assert effective["api_key"] == "secret-config-key"
    persisted = store.path.read_text(encoding="utf-8")
    assert "secret-config-key" not in persisted
    public = store.public()
    assert "secret-config-key" not in json.dumps(public)
    assert public["sections"]["text"]["has_api_key"] is True
    assert public["sections"]["text"]["key_masked"].endswith("key")
    assert public["storage"]["kind"] == "windows_dpapi"
    store.update_section("text", {"enabled": False})
    disabled = store.effective("text")
    assert disabled["source"] == "user_disabled"
    assert disabled["enabled"] is False
    store.delete("text")
    assert store.effective("text")["source"] == "not_configured"


def test_evidence_chain_links_figure_caption_body_reference() -> None:
    items = [
        {
            "evidence_id": "E0001",
            "kind": "text",
            "text": "As shown in Figure 2, the fusion module receives both inputs.",
            "page_number": 2,
        },
        {
            "evidence_id": "E0002",
            "kind": "image_analysis",
            "image_id": "paper_p2_fig2",
            "asset_id": "asset-2",
            "figure_number": "Figure 2",
            "caption": "Figure 2. Overall architecture.",
            "section": "Method",
            "page_number": 2,
            "text": "Figure 2. Overall architecture. Fusion module diagram.",
        },
    ]
    LiteratureService._attach_figure_evidence_chains(items)
    chain = items[1]["evidence_chain"]
    assert chain["related_section"] == "method"
    assert chain["body_reference_evidence_ids"] == ["E0001"]
    assert "fusion module" in chain["body_reference_quotes"][0]
    document = {
        "layout": {
            "pages": [
                {
                    "page_number": 2,
                    "blocks": [
                        {
                            "block_id": "p2_b2",
                            "type": "image",
                            "image_id": "paper_p2_fig2",
                            "reading_order": 2,
                        }
                    ],
                }
            ]
        }
    }
    persisted = LiteratureService._persist_figure_evidence_chains(
        document,
        {"E0002": items[1]},
    )
    assert persisted[0]["summary_evidence_id"] == "E0002"
    assert (
        document["layout"]["pages"][0]["blocks"][0]["evidence_chain"][
            "image_id"
        ]
        == "paper_p2_fig2"
    )


def test_formal_application_mounts_literature_routes_and_assets() -> None:
    from app.main import create_app

    root = Path(__file__).resolve().parents[1]
    app = create_app()
    paths = app.openapi()["paths"]
    assert "/api/v1/literature/bootstrap" in paths
    assert "/api/v1/literature/translation-jobs" in paths
    assert "/api/v1/literature/ocr/health" in paths
    assert "/api/v1/settings/models" in paths
    assert "/api/v1/settings/models/text" in paths
    assert "/api/v1/settings/models/vision" in paths
    assert "/api/v1/settings/models/ocr" in paths
    assert "/api/v1/settings/models/discover/{config_type}" in paths
    assert "/api/v1/settings/models/vision/use-text" in paths
    html = (root / "static" / "index.html").read_text(encoding="utf-8")
    assert "/static/features/literature/index.js" in html
    assert "/static/styles/features/literature.css" in html
