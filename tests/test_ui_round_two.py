from __future__ import annotations

import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from app.deps import get_container
from app.main import create_app


ROOT = Path(__file__).resolve().parents[1]


def _login(client: TestClient) -> str:
    response = client.post(
        "/api/v1/experience/login",
        json={"student_id": "2527405091", "password": "740591"},
    )
    assert response.status_code == 200
    return response.json()["student_id"]


def _profile(client: TestClient, label: str) -> dict:
    response = client.post(
        "/api/v1/learning/model-profiles",
        json={
            "name": f"Round 2 {label} {uuid.uuid4().hex[:6]}",
            "provider": "custom",
            "model": f"round-two-{label}-{uuid.uuid4().hex[:6]}",
            "base_url": "https://example.invalid/v1",
            "api_key": "sk-round-two-test",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_chat_request_uses_the_explicitly_selected_profile(monkeypatch) -> None:
    container = get_container()
    calls: list[str] = []

    def fake_chat(credentials, **_kwargs):
        calls.append(credentials["model"])
        return "1 + 1 = 2"

    monkeypatch.setattr(container.learning, "_chat", fake_chat)
    with TestClient(create_app()) as client:
        owner = _login(client)
        first = _profile(client, "first")
        second = _profile(client, "second")
        for profile in (first, second):
            container.learning_store.update_vision_profile_test(
                profile["id"],
                owner,
                status="ok",
                message="测试连接正常",
            )
        client.post(
            f"/api/v1/learning/model-profiles/{first['id']}/activate"
        )

        try:
            response = client.post(
                "/api/v1/learning/ai/chat",
                json={
                    "message": "1 + 1 等于几？",
                    "model_profile_id": second["id"],
                },
            )
            assert response.status_code == 200, response.text
            assert calls == [second["model"]]
        finally:
            client.delete(f"/api/v1/learning/model-profiles/{first['id']}")
            client.delete(f"/api/v1/learning/model-profiles/{second['id']}")


def test_today_date_and_completed_filter_are_title_level_controls() -> None:
    script = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    styles = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")

    assert "inlineDate" in script
    assert 'type="checkbox" data-toggle-today-completed' in script
    assert "today-completed-filter" in styles


def test_agent_mode_has_only_the_outer_mode_switch() -> None:
    script = (ROOT / "static" / "agent-workspace.js").read_text(encoding="utf-8")
    app_script = (ROOT / "static" / "app.js").read_text(encoding="utf-8")

    assert 'id="agent-environment"' not in script
    assert 'id="ai-environment-select"' not in app_script
    assert "Desktop 本地工作区" in script
    assert "agent-environment-badge" in script


def test_normal_chat_exposes_model_selection_and_sends_profile_id() -> None:
    script = (ROOT / "static" / "app.js").read_text(encoding="utf-8")

    assert 'id="ai-model-select"' in script
    assert "model_profile_id: selectedModelProfileId" in script
    assert "data-model-detail" in script


def test_normal_chat_is_history_only_without_project_controls() -> None:
    script = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    normal_render = script.split("function renderAiChat(", 1)[1].split(
        "window.renderStudyForgeChat = renderAiChat",
        1,
    )[0]

    assert "renderAiHistoryList()" in normal_render
    for removed in (
        "data-ai-project-new",
        "data-ai-project-folder",
        'id="ai-project-select"',
        'id="ai-permission-select"',
        "renderAiWorkspacePanel(project)",
    ):
        assert removed not in normal_render
    assert "context: ''" in script
    send_function = script.split("async function sendAiMessage()", 1)[1].split(
        "async function refreshLearningPlan()",
        1,
    )[0]
    assert "executeLocalFileCreationCommand(message)" not in send_function


def test_single_question_input_modes_hide_the_inactive_panel() -> None:
    script = (ROOT / "static" / "exambank.js").read_text(encoding="utf-8")
    styles = (ROOT / "static" / "exambank.css").read_text(encoding="utf-8")

    assert 'data-single-input-panel="text"' in script
    assert "panel.hidden = !active" in script
    assert "grid-column: 1 / -1" in styles


def test_ai_layout_uses_themed_functional_scrollbars() -> None:
    styles = (ROOT / "static" / "agent-workspace.css").read_text(encoding="utf-8")
    app_styles = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")

    assert ".agent-view ::-webkit-scrollbar" in styles
    assert ".agent-theme-dark .agent-workspace-shell" in styles
    assert ".view-page-ai-chat .ai-chat-scroll" in app_styles


def test_exam_countdown_has_compact_follow_up_list() -> None:
    script = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    styles = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")

    assert "exam-countdown-primary" in script
    assert "exam-countdown-compact-list" in script
    assert ".exam-countdown-compact-list" in styles
