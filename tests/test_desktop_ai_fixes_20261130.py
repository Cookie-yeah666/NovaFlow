from __future__ import annotations

import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.main import create_app


ROOT = Path(__file__).resolve().parents[1]


def test_runtime_handshake_is_written_only_after_readiness(tmp_path) -> None:
    from app.desktop.runtime import RuntimeLaunchConfig, _configure_logging

    config = RuntimeLaunchConfig.allocate(tmp_path)
    assert not config.handshake_path.exists()
    log_path = _configure_logging(tmp_path)
    assert log_path.is_file()

    config.write_handshake()
    payload = json.loads(config.handshake_path.read_text(encoding="utf-8"))
    assert payload["url"] == config.url
    assert payload["token"] == config.token


def test_desktop_xhr_and_fetch_share_runtime_security_headers() -> None:
    source = (ROOT / "static" / "desktop.js").read_text(encoding="utf-8")
    assert "XMLHttpRequest.prototype.open" in source
    assert "XMLHttpRequest.prototype.send" in source
    assert "X-StudyForge-Runtime-Token" in source
    assert "X-StudyForge-Runtime-Request" in source
    assert "requestUrl.origin === window.location.origin" in source


def test_logged_in_knowledge_page_keeps_reader_and_chat_tabs() -> None:
    source = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    render_knowledge = source.split("function renderKnowledge()", 1)[1].split(
        "function renderReaderBlock", 1
    )[0]
    assert "state.user && !state.user.anonymous" not in render_knowledge
    assert "['reader', '教材阅读']" in render_knowledge
    assert "['chat', '知识问答']" in render_knowledge


def test_desktop_model_actions_have_real_fallbacks_and_discovery_feedback() -> None:
    app_source = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    styles = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")
    shell = (ROOT / "desktop" / "src-tauri" / "src" / "lib.rs").read_text(
        encoding="utf-8"
    )
    splash = (ROOT / "desktop" / "web" / "splash.js").read_text(encoding="utf-8")
    assert "openExternalUrl" in app_source
    assert "document.execCommand('copy')" in app_source
    assert "/api/v1/learning/model-profiles/discover" in app_source
    assert "正在请求模型列表" in app_source
    assert ".dock-import svg" in styles
    assert ".document-answer-dock > header .dock-close" in styles
    assert "JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE" in shell
    assert "CREATE_NO_WINDOW" in shell
    assert "wait_for_health" in shell
    assert "desktop_startup_error" in splash
    assert "desktop_restart" in splash


def test_model_discovery_calls_provider_models_endpoint(monkeypatch) -> None:
    real_client = httpx.Client
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        assert request.headers["authorization"] == "Bearer sk-test"
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "deepseek-chat"},
                    {"id": "deepseek-reasoner"},
                    {"id": "deepseek-chat"},
                ]
            },
        )

    def client_factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr("app.learning.service.httpx.Client", client_factory)
    with TestClient(create_app()) as client:
        login = client.post(
            "/api/v1/experience/login",
            json={"student_id": "2527405091", "password": "740591"},
        )
        assert login.status_code == 200
        response = client.post(
            "/api/v1/learning/model-profiles/discover",
            json={
                "base_url": "https://models.example.invalid/v1",
                "api_key": "sk-test",
            },
        )
    assert response.status_code == 200, response.text
    assert [item["id"] for item in response.json()["models"]] == [
        "deepseek-chat",
        "deepseek-reasoner",
    ]
    assert seen == ["https://models.example.invalid/v1/models"]
